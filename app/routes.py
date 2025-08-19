from flask import session
from .database import db  
from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app
from flask_login import login_user, logout_user, login_required, current_user
from .models import Income, Expense, User, CompanyAccount,PaymentPlan
from .forms import CompanyAccountForm, LoginForm, PaymentPlanForm, RegistrationForm, IncomeForm, ExpenseForm,ProfileForm, SettingsForm, UserEditForm 
from .utils import role_required, permission_required
import csv
from io import StringIO
from flask import Response
from sqlalchemy import func,desc
from datetime import datetime, timedelta
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from io import BytesIO
from urllib.parse import quote




bp = Blueprint('main', __name__)

PER_PAGE = 10  # 分页大小

@bp.route('/users')
@login_required
@role_required('admin')  # 仅管理员可访问
def user_list():
    page = request.args.get('page', 1, type=int)
    users = User.query.order_by(User.id).paginate(page=page, per_page=PER_PAGE)
    
    return render_template('auth/user_list.html', 
                          users=users,
                          company_accounts=CompanyAccount.query.all(),
                          selected_company_account=session.get('selected_company_account_id'))

@bp.route('/users/<int:user_id>/edit', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def edit_user(user_id):
    user = User.query.get_or_404(user_id)
    
    # 禁止修改自己的角色为非管理员
    if user.id == current_user.id and user.role == 'admin':
        can_change_role = False
    else:
        can_change_role = True
    
    form = UserEditForm(obj=user)
    
    # 如果是修改自己且是管理员，锁定角色选择
    if not can_change_role:
        form.role.choices = [('admin', '管理员')]
        form.role.data = 'admin'
        form.role.render_kw = {'disabled': True}
    
    if form.validate_on_submit():
        # 检查邮箱是否已被其他用户使用
        existing_user = User.get_by_email(form.email.data)
        if existing_user and existing_user.id != user.id:
            flash('该邮箱已被其他用户使用', 'danger')
            return render_template('auth/edit_user.html', form=form, user=user)
        
        user.name = form.name.data
        user.email = form.email.data
        if can_change_role:
            user.role = form.role.data
        
        try:
            db.session.commit()
            flash('用户信息更新成功', 'success')
            return redirect(url_for('main.user_list'))
        except Exception as e:
            db.session.rollback()
            flash(f'更新失败: {str(e)}', 'danger')
    
    return render_template('auth/edit_user.html', form=form, user=user, can_change_role=can_change_role)

@bp.route('/users/<int:user_id>/delete', methods=['POST'])
@login_required
@role_required('admin')
def delete_user(user_id):
    user = User.query.get_or_404(user_id)
    
    # 禁止删除自己
    if user.id == current_user.id:
        flash('不能删除自己的账户', 'danger')
        return redirect(url_for('main.user_list'))
    
    try:
        db.session.delete(user)
        db.session.commit()
        flash(f'用户 {user.name} 已删除', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'删除失败: {str(e)}', 'danger')
    
    return redirect(url_for('main.user_list'))

@bp.route('/')
@login_required
def index():
    company_accounts = CompanyAccount.query.all()
    selected_company_account_id = session.get('selected_company_account_id')
    
    # +++ 新增：计算所有账户余额 +++
    account_balances = []
    for account in company_accounts:
        balance = account.current_balance()
        account_balances.append({
            'id': account.id,
            'name': account.name,
            'bank_name': account.bank_name,
            'account_number': account.account_number,
            'balance': balance
        })

    # 如果没有选择账户，显示提示
    if not selected_company_account_id:
        return render_template('index.html',
                               company_accounts=company_accounts)
    
    # 只获取当前账户的数据
    selected_company_account = CompanyAccount.query.get(selected_company_account_id)
    
    income_query = Income.query.filter_by(company_account_id=selected_company_account_id)
    expense_query = Expense.query.filter_by(company_account_id=selected_company_account_id)
    
    # 仅当选择了公司账户时才计算财务数据
    if selected_company_account:
        # 根据选中的账户过滤数据
        income_query = Income.query.filter_by(company_account_id=selected_company_account.id)
        expense_query = Expense.query.filter_by(company_account_id=selected_company_account.id)
        
        total_income = income_query.with_entities(func.sum(Income.amount)).scalar() or 0.0
        total_expense = expense_query.with_entities(func.sum(Expense.amount)).scalar() or 0.0
        income_count = income_query.count()
        expense_count = expense_query.count()
        balance = total_income - total_expense
        
        recent_incomes = income_query.order_by(Income.date.desc()).limit(5).all()
        recent_expenses = expense_query.order_by(Expense.date.desc()).limit(5).all()
    else:
        # 未选择账户时的默认值
        total_income = total_expense = balance = 0.0
        income_count = expense_count = 0
        recent_incomes = recent_expenses = []
    
    return render_template('index.html',
                           total_income=total_income,
                           total_expense=total_expense,
                           balance=balance,
                           income_count=income_count,
                           expense_count=expense_count,
                           recent_incomes=recent_incomes,
                           recent_expenses=recent_expenses,
                           company_accounts=company_accounts,
                           selected_company_account=selected_company_account,
                           account_balances=account_balances)

@bp.route('/login', methods=['GET', 'POST'])
def login():
    form = LoginForm()
    
    # 获取当前选择的公司账户（如果存在）
    selected_company_account = None
    selected_company_account_id = session.get('selected_company_account_id')
    if selected_company_account_id:
        selected_company_account = CompanyAccount.query.get(selected_company_account_id)
    
    # 获取所有公司账户列表
    company_accounts = CompanyAccount.query.all()
    
    if form.validate_on_submit():
        user = User.get_by_email(form.email.data)
        if user and user.check_password(form.password.data):
            login_user(user, remember=form.remember.data)
            flash('登录成功!', 'success')
            return redirect(url_for('main.index'))
        flash('邮箱或密码错误', 'danger')
    
    # 传递必要的变量给模板
    return render_template('auth/login.html', 
                          form=form,
                          selected_company_account=selected_company_account,
                          company_accounts=company_accounts)

@bp.route('/logout')
@login_required
def logout():
    logout_user()
    flash('您已成功登出', 'success')
    return redirect(url_for('main.index'))

@bp.route('/register', methods=['GET', 'POST'])
@role_required('admin')  # 新增：仅管理员可访问
def register():
    # 获取当前选择的公司账户（如果存在）
    selected_company_account = None
    selected_company_account_id = session.get('selected_company_account_id')
    if selected_company_account_id:
        selected_company_account = CompanyAccount.query.get(selected_company_account_id)
    
    # 获取所有公司账户列表
    company_accounts = CompanyAccount.query.all()

    form = RegistrationForm()
    
    # 管理员可以选择所有角色
    form.role.choices = [('user', '普通用户'), ('accountant', '会计'), ('admin', '管理员')]
    
    if form.validate_on_submit():
        success, message = User.create(
            form.name.data, 
            form.email.data, 
            form.password.data, 
            form.role.data
        )
        if success:
            flash(f'用户 {form.name.data} 注册成功!', 'success')
            return redirect(url_for('main.user_list'))  # 注册后跳转到用户列表
        else:
            flash(f'注册失败: {message}', 'danger')
    
    # 显示表单错误
    if form.errors:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{getattr(form, field).label.text}: {error}", 'danger')
    
    return render_template('auth/register.html', 
                          form=form,
                          selected_company_account=selected_company_account,
                          company_accounts=company_accounts)

@bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    form = ProfileForm()
    if form.validate_on_submit():
        current_user.name = form.name.data
        current_user.email = form.email.data
        try:
            db.session.commit()
            flash('个人资料更新成功', 'success')
            return redirect(url_for('main.profile'))
        except Exception as e:
            db.session.rollback()
            flash(f'更新失败: {str(e)}', 'danger')
    return render_template('profile.html', form=form)

@bp.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    form = SettingsForm()
    
    if form.validate_on_submit():
        # 验证当前密码
        if not current_user.check_password(form.current_password.data):
            form.current_password.errors.append('当前密码不正确')
            return render_template('settings.html', form=form)
        
        # 更新个人资料
        current_user.name = form.name.data
        current_user.email = form.email.data
        
        # 更新密码（如果填写了新密码）
        if form.new_password.data:
            current_user.set_password(form.new_password.data)
        
        try:
            db.session.commit()
            flash('设置更新成功！', 'success')
            return redirect(url_for('main.settings'))
        except Exception as e:
            db.session.rollback()
            flash(f'更新失败: {str(e)}', 'danger')
    
    return render_template('settings.html', form=form)


@bp.route('/incomes')
@login_required
@permission_required('view')
def list_incomes():
    page = request.args.get('page', 1, type=int)
    selected_company_account_id = session.get('selected_company_account_id')
    
    if not selected_company_account_id:
        flash('请先选择公司账户', 'danger')
        return redirect(url_for('main.index'))
    
    # 只查询当前账户的收入记录
    incomes = Income.query.filter_by(company_account_id=selected_company_account_id)\
                          .order_by(Income.date.desc())\
                          .paginate(page=page, per_page=PER_PAGE)
    
    selected_company_account = CompanyAccount.query.get(selected_company_account_id)
    company_accounts = CompanyAccount.query.all()

    return render_template('income/list.html', 
                           incomes=incomes,
                           company_accounts=company_accounts,
                           selected_company_account=selected_company_account)
@bp.route('/incomes/add', methods=['GET', 'POST'])
@login_required
@permission_required('edit')
def add_income():
    selected_company_account_id = session.get('selected_company_account_id')
    
    if not selected_company_account_id:
        flash('请先选择公司账户', 'danger')
        return redirect(url_for('main.index'))
    
    selected_company_account = CompanyAccount.query.get(selected_company_account_id)
    
    form = IncomeForm()
    
    # 更新为正确的字段名：company_account_id
    if hasattr(form, 'company_account_id'):
        del form.company_account_id
    
    if form.validate_on_submit():
        income = Income.create(
            form.date.data,
            form.responsible_person.data,
            form.project_or_category.data,
            form.summary.data,
            form.remark.data,
            form.amount.data,
            selected_company_account_id
        )
        
        if income:
            flash('收入记录添加成功!', 'success')
            return redirect(url_for('main.list_incomes'))
        else:
            flash('添加收入记录失败', 'danger')
    
    return render_template('income/add.html', 
                           form=form,
                           selected_company_account=selected_company_account)
@bp.route('/incomes/<int:income_id>/edit', methods=['GET', 'POST'])
@login_required
@permission_required('edit')
def edit_income(income_id):
    income = Income.query.get_or_404(income_id)
    
    # 使用正确的字段初始化表单
    form = IncomeForm(
        amount=income.amount,
        date=income.date,
        responsible_person=income.responsible_person,
        project_or_category=income.project_or_category,
        summary=income.summary,
        remark=income.remark,
        company_account_id=income.company_account_id
    )
    
    # 设置公司账户选项
    accounts = [CompanyAccount.query.get(session['selected_company_account_id'])]
    
    
    # 使用正确的字段名：company_account_id
    form.company_account_id.choices = [(a.id, f"{a.name} ({a.account_number})") for a in accounts]
    form.company_account_id.data = income.company_account_id
    
    # 获取当前选择的公司账户
    selected_company_account = CompanyAccount.query.get(session.get('selected_company_account_id'))
    
    if form.validate_on_submit():
        # 确保更新所有字段
        income.amount = form.amount.data
        income.date = form.date.data
        income.responsible_person = form.responsible_person.data
        income.project_or_category = form.project_or_category.data
        income.summary = form.summary.data
        income.remark = form.remark.data
        income.company_account_id = form.company_account_id.data  # 使用正确的字段名
        
        try:
            db.session.commit()
            flash('收入记录更新成功!', 'success')
            return redirect(url_for('main.list_incomes'))
        except Exception as e:
            db.session.rollback()
            flash(f'更新收入记录失败: {str(e)}', 'danger')
    # 显示所有表单错误
    if form.errors:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{getattr(form, field).label.text}: {error}", 'danger')   
    
    return render_template('income/edit.html', 
                          form=form, 
                          income=income,
                          selected_company_account=selected_company_account)



@bp.route('/incomes/<int:income_id>/delete', methods=['POST'])
@login_required
@permission_required('edit')
def delete_income(income_id):
    income = Income.query.get_or_404(income_id)
    try:
        db.session.delete(income)
        db.session.commit()
        flash('收入记录删除成功!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'删除收入记录失败: {str(e)}', 'danger')
    return redirect(url_for('main.list_incomes'))

@bp.route('/expenses')
@login_required
@permission_required('view')
def list_expenses():
    page = request.args.get('page', 1, type=int)
    selected_company_account_id = session.get('selected_company_account_id')
    
    if not selected_company_account_id:
        flash('请先选择公司账户', 'danger')
        return redirect(url_for('main.index'))
    
    # 只查询当前账户的支出记录
    expenses = Expense.query.filter_by(company_account_id=selected_company_account_id)\
                            .order_by(Expense.date.desc())\
                            .paginate(page=page, per_page=PER_PAGE)
    
    selected_company_account = CompanyAccount.query.get(selected_company_account_id)
    company_accounts = CompanyAccount.query.all()

    return render_template('expense/list.html', 
                           expenses=expenses,
                           company_accounts=company_accounts,
                           selected_company_account=selected_company_account)

@bp.route('/expenses/add', methods=['GET', 'POST'])
@login_required
@permission_required('edit')
def add_expense():
    selected_company_account_id = session.get('selected_company_account_id')
    
    if not selected_company_account_id:
        flash('请先选择公司账户', 'danger')
        return redirect(url_for('main.index'))
    
    selected_company_account = CompanyAccount.query.get(selected_company_account_id)
    
    form = ExpenseForm()
    
    # 计算当前账户余额
    total_income = Income.query.filter_by(
        company_account_id=selected_company_account_id
    ).with_entities(func.sum(Income.amount)).scalar() or 0.0
    
    total_expense = Expense.query.filter_by(
        company_account_id=selected_company_account_id
    ).with_entities(func.sum(Expense.amount)).scalar() or 0.0
    
    current_balance = total_income - total_expense
    
    # 更新为正确的字段名：company_account_id
    if hasattr(form, 'company_account_id'):
        del form.company_account_id
    
    if form.validate_on_submit():
        # 检查余额是否足够
        if form.amount.data > current_balance:
            flash(f'账户余额不足！当前余额: {current_balance:.2f}元，无法添加{form.amount.data:.2f}元的支出', 'danger')
            return render_template('expense/add.html', 
                                   form=form,
                                   selected_company_account=selected_company_account,
                                   current_balance=current_balance)
        
        expense = Expense.create(
            form.date.data,
            form.responsible_person.data,
            form.project_or_category.data,
            form.summary.data,
            form.remark.data,
            form.amount.data,
            selected_company_account_id
        )
        
        if expense:
            flash('支出记录添加成功!', 'success')
            return redirect(url_for('main.list_expenses'))
        else:
            flash('添加支出记录失败', 'danger')
    
    return render_template('expense/add.html', 
                           form=form,
                           selected_company_account=selected_company_account,
                           current_balance=current_balance)

@bp.route('/expenses/<int:expense_id>/edit', methods=['GET', 'POST'])
@login_required
@permission_required('edit')
def edit_expense(expense_id):
    expense = Expense.query.get_or_404(expense_id)
    
    # 使用表单数据初始化，而不是obj=expense（避免旧数据干扰）
    form = ExpenseForm(request.form if request.method == 'POST' else None,
                       amount=expense.amount,
                       date=expense.date,
                       responsible_person=expense.responsible_person,
                       project_or_category=expense.project_or_category,
                       summary=expense.summary,
                       remark=expense.remark)
    
    # 设置公司账户选项
    accounts = [CompanyAccount.query.get(session['selected_company_account_id'])]
    form.company_account_id.choices = [(a.id, f"{a.name} ({a.account_number})") for a in accounts]
    form.company_account_id.data = expense.company_account_id
    
    # 获取当前选中的公司账户
    selected_company_account = CompanyAccount.query.get(session.get('selected_company_account_id'))
    
    # 计算当前账户余额
    total_income = Income.query.filter_by(
        company_account_id=selected_company_account.id
    ).with_entities(func.sum(Income.amount)).scalar() or 0.0
    
    total_expense = Expense.query.filter_by(
        company_account_id=selected_company_account.id
    ).with_entities(func.sum(Expense.amount)).scalar() or 0.0
    
    current_balance = total_income - total_expense
    
    if form.validate_on_submit():
        # 计算金额变化
        amount_change = form.amount.data - expense.amount
        
        # 如果金额增加，检查增加的部分是否超过当前余额
        if amount_change > 0 and amount_change > current_balance:
            flash(f'账户余额不足！当前可用余额: {current_balance:.2f}元，无法增加支出金额{amount_change:.2f}元', 'danger')
            return render_template('expense/edit.html', 
                                  form=form, 
                                  expense=expense,
                                  selected_company_account=selected_company_account,
                                  current_balance=current_balance)
        
        # 更新所有字段
        expense.amount = form.amount.data
        expense.date = form.date.data
        expense.responsible_person = form.responsible_person.data
        expense.project_or_category = form.project_or_category.data
        expense.summary = form.summary.data
        expense.remark = form.remark.data
        expense.company_account_id = form.company_account_id.data
        
        try:
            db.session.commit()
            flash('支出记录更新成功!', 'success')
            return redirect(url_for('main.list_expenses'))
        except Exception as e:
            db.session.rollback()
            flash(f'更新支出记录失败: {str(e)}', 'danger')
    
    # 显示所有表单错误
    if form.errors:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{getattr(form, field).label.text}: {error}", 'danger')
    
    return render_template('expense/edit.html', 
                          form=form, 
                          expense=expense,
                          selected_company_account=selected_company_account,
                          current_balance=current_balance)

@bp.route('/expenses/<int:expense_id>/delete', methods=['POST'])
@login_required
@permission_required('edit')
def delete_expense(expense_id):
    expense = Expense.query.get_or_404(expense_id)
    try:
        db.session.delete(expense)
        db.session.commit()
        flash('支出记录删除成功!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'删除支出记录失败: {str(e)}', 'danger')
    return redirect(url_for('main.list_expenses'))

@bp.route('/report')
@login_required
def report():
    account_id = session.get('selected_company_account_id')
    year = request.args.get('year', datetime.now().year, type=int)
    month = request.args.get('month', datetime.now().month, type=int)
    
    if not account_id:
        flash('请先选择公司账户', 'danger')
        return redirect(url_for('main.index'))
    
    # 获取报表数据（包含期初余额）
    starting_balance, records = get_report_data(account_id, year, month)
    total_income = sum(r['amount'] for r in records if r['type'] == 'income')
    total_expense = sum(r['amount'] for r in records if r['type'] == 'expense')
    
    # 获取年份列表（最近5年）
    current_year = datetime.now().year
    years = list(range(current_year - 4, current_year + 1))
    
    selected_company_account = CompanyAccount.query.get(account_id)
    company_accounts = CompanyAccount.query.all()

    def now():
        return datetime.now()

    return render_template('report.html', 
                           records=records,
                           starting_balance=starting_balance,  # 传递期初余额
                           total_income=total_income,
                           total_expense=total_expense,
                           years=years,
                           current_year=year,
                           current_month=month,
                           current_date=datetime(year, month, 1),
                           company_accounts=company_accounts,
                           selected_company_account=selected_company_account,
                           now=now)


PER_PAGE = 15  # 分页大小


@bp.route('/company_accounts')
@login_required
@permission_required('view')
def list_company_accounts():
    # 添加分页功能
    page = request.args.get('page', 1, type=int)
    company_accounts = CompanyAccount.query.order_by(CompanyAccount.id).paginate(page=page, per_page=PER_PAGE)

    # 获取所有公司账户
    all_company_accounts = CompanyAccount.query.all()

    if request.method == 'POST':
        selected_company_account_id = request.form.get('company_account_id')
        session['selected_company_account_id'] = selected_company_account_id

    selected_company_account = None
    if session.get('selected_company_account_id'):
        selected_company_account = CompanyAccount.query.get(session['selected_company_account_id'])

    return render_template('company_account/list.html', 
                           company_accounts=company_accounts,
                           all_company_accounts=all_company_accounts,
                           selected_company_account=selected_company_account)

@bp.route('/company_accounts/add', methods=['GET', 'POST'])
@login_required
@permission_required('edit')
def add_company_account():
    form = CompanyAccountForm()
    selected_company_account_id = session.get('selected_company_account_id')
    selected_company_account = None
    if selected_company_account_id:
        selected_company_account = CompanyAccount.query.get(selected_company_account_id)
    
    if form.validate_on_submit():
        # 传入银行名称
        if CompanyAccount.create(
            form.name.data, 
            form.account_number.data,
            form.bank_name.data  # 添加银行名称
        ):
            flash('公司账户添加成功!', 'success')
            return redirect(url_for('main.list_company_accounts'))
        flash('添加公司账户失败', 'danger')
    
    return render_template('company_account/add.html', 
                           form=form,
                           selected_company_account=selected_company_account)
@bp.route('/company_accounts/<int:account_id>/edit', methods=['GET', 'POST'])
@login_required
@permission_required('edit')
def edit_company_account(account_id):
    account = CompanyAccount.query.get_or_404(account_id)
    form = CompanyAccountForm(obj=account)
    
    # 获取当前选择的公司账户
    selected_company_account_id = session.get('selected_company_account_id')
    selected_company_account = CompanyAccount.query.get(selected_company_account_id)
    
    if form.validate_on_submit():
        form.populate_obj(account)
        try:
            db.session.commit()
            flash('公司账户信息更新成功!', 'success')
            return redirect(url_for('main.list_company_accounts'))
        except Exception as e:
            db.session.rollback()
            flash(f'更新公司账户信息失败: {str(e)}', 'danger')
    
    return render_template('company_account/edit.html', form=form, account=account, selected_company_account=selected_company_account)

@bp.route('/company_accounts/<int:account_id>/delete', methods=['POST'])
@login_required
@permission_required('edit')
def delete_company_account(account_id):
    account = CompanyAccount.query.get_or_404(account_id)
    try:
        # 删除关联的收入记录
        Income.query.filter_by(company_account_id=account_id).delete()
        # 删除关联的支出记录
        Expense.query.filter_by(company_account_id=account_id).delete()
        
        db.session.delete(account)
        db.session.commit()
        flash('公司账户删除成功!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'删除公司账户失败: {str(e)}', 'danger')
    return redirect(url_for('main.list_company_accounts'))


@bp.route('/select_company_account', methods=['POST'])
@login_required
def select_company_account():
    # 获取提交的账户ID和当前页面URL
    account_id = request.form.get('company_account_id')
    current_url = request.form.get('current_url', url_for('main.index'))  # 默认为首页
    
    # 验证账户ID并存储到session
    if account_id and CompanyAccount.query.get(account_id):
        session['selected_company_account_id'] = account_id
        flash('账户切换成功', 'success')
    else:
        flash('无效的账户', 'danger')
    
    # 重定向到当前页面（而非固定首页）
    return redirect(current_url)

@bp.before_app_request
def check_selected_company_account():
    # 需要账户的页面列表
    protected_endpoints = [
        'main.add_income', 
        'main.add_expense', 
        'main.list_incomes',
        'main.list_expenses',
        'main.report'
    ]
    
    if request.endpoint in protected_endpoints and not session.get('selected_company_account_id'):
        flash('请先选择公司账户', 'danger')
        return redirect(url_for('main.index'))
    


@bp.route('/export_report')
@login_required
def export_report():
    account_id = session.get('selected_company_account_id')
    year = request.args.get('year', datetime.now().year, type=int)
    month = request.args.get('month', datetime.now().month, type=int)
    
    if not account_id:
        flash('请先选择公司账户', 'danger')
        return redirect(url_for('main.index'))
    
    # 获取公司账户对象
    selected_company_account = CompanyAccount.query.get(account_id)
    if not selected_company_account:
        flash('公司账户不存在', 'danger')
        return redirect(url_for('main.index'))
    
    # 获取账户名称用于文件名
    account_name = selected_company_account.name
    
    # 获取报表数据
    starting_balance, records = get_report_data(account_id, year, month)
    total_income = sum(r['amount'] for r in records if r['type'] == 'income')
    total_expense = sum(r['amount'] for r in records if r['type'] == 'expense')
    balance = total_income - total_expense
    
    # 创建Excel工作簿
    wb = Workbook()
    ws = wb.active
    ws.title = f"{year}年{month}月报表"
    
    # 添加标题行 (贷款账户XXXX年XX月出纳日记账)
    title_row = f"{selected_company_account.name}{year}年{month}月出纳日记账"
    ws.append([title_row])
    # 合并标题单元格 (A1:I1)
    ws.merge_cells('A1:I1')
    title_cell = ws['A1']
    title_cell.font = Font(bold=True, size=14)
    title_cell.alignment = Alignment(horizontal='center', vertical='center')
    
    # 修改：将公账、账号、银行信息合并到一行
    account_info = f"公账：{selected_company_account.name} | 账号：{selected_company_account.account_number} | 银行：{selected_company_account.bank_name}"
    ws.append([account_info])
    ws.merge_cells('A2:I2')
    account_info_cell = ws['A2']
    account_info_cell.font = Font(bold=True)
    account_info_cell.alignment = Alignment(horizontal='center')  # 居中显示
    
    # 添加空行分隔
    ws.append([])
    
    # 设置表头
    headers = [
        '序号', '日期', '归属负责人', '归属项目/分类', 
        '摘要描述', '收入金额', '支出金额', '余额', '备注'
    ]
    ws.append(headers)
    
    # 设置表头样式
    header_font = Font(bold=True)
    header_alignment = Alignment(horizontal='center', vertical='center')
    thin_border = Border(left=Side(style='thin'), 
                         right=Side(style='thin'), 
                         top=Side(style='thin'), 
                         bottom=Side(style='thin'))
    
    for col in range(1, len(headers) + 1):
        cell = ws.cell(row=4, column=col)  # 修改：行号改为4（因为前面有3行）
        cell.font = header_font
        cell.alignment = header_alignment
        cell.border = thin_border
    
    # 填充数据
    row_index = 5  # 修改：起始行号改为5
    starting_balance = records[0]['balance'] - records[0]['amount'] if records else 0
    
    # 添加起始余额行
    ws.append([
        1,
        f"{year}.{month:02d}.01",
        "",
        "",
        "用补余额：",
        None,
        None,
        starting_balance,
        ""
    ])
    
    # 设置起始余额行样式 - 确保序号1的行居中
    for col in range(1, len(headers) + 1):
        cell = ws.cell(row=row_index, column=col)
        cell.border = thin_border
        
        # 设置数字格式
        if col in [6, 7, 8]:  # F、G、H列（收入、支出、余额）
            if cell.value is not None:
                cell.number_format = '0.00'
        
        # 设置文本居中 - 确保序号1的行所有单元格都居中
        cell.alignment = Alignment(horizontal='center', vertical='center')  # 修改：添加垂直居中
    
    row_index += 1
    
    # 添加记录行
    for i, record in enumerate(records, start=2):
        row_data = [
            i,
            record['date'].strftime('%Y.%m.%d'),
            record['responsible_person'],
            record['project_or_category'],
            record['summary'],
            record['amount'] if record['type'] == 'income' else None,
            record['amount'] if record['type'] == 'expense' else None,
            record['balance'],
            record['remark']
        ]
        ws.append(row_data)
        
        # 设置行样式
        for col in range(1, len(headers) + 1):
            cell = ws.cell(row=row_index, column=col)
            cell.border = thin_border
            
            # 设置数字格式
            if col in [6, 7, 8]:  # F、G、H列（收入、支出、余额）
                if cell.value is not None:
                    cell.number_format = '0.00'
            
            # 设置文本居中
            if col in [1, 2, 6, 7, 8]:  # 序号、日期、收入、支出、余额列
                cell.alignment = Alignment(horizontal='center')
        
        row_index += 1
    
    # 添加5行空行
    for i in range(5):
        ws.append([])
        row_index += 1
    
    # 添加汇总行
    # 计算最终余额（包含期初余额）
    final_balance = starting_balance + total_income - total_expense

    # 本月实际收、发放汇总
    ws.append([''] * 5 + ['本月实际收、发放汇总', total_income, total_expense, final_balance, ''])

    # 收入总额 / 支出总额 / 余额
    ws.append([''] * 5 + ['收入总额 / 支出总额 / 余额', total_income, total_expense, final_balance, ''])
        
    # 设置汇总行样式
    for col in range(5, 10):  # 从E列到I列
        # 第一行汇总
        cell1 = ws.cell(row=row_index, column=col)
        cell1.font = Font(bold=True)
        cell1.border = thin_border
        
        # 第二行汇总
        cell2 = ws.cell(row=row_index+1, column=col)
        cell2.font = Font(bold=True)
        cell2.border = thin_border
        
        # 设置数字格式
        if col in [6, 7, 8]:  # F、G、H列
            if cell1.value is not None:
                cell1.number_format = '0.00'
            if cell2.value is not None:
                cell2.number_format = '0.00'
    
    # 设置列宽
    column_widths = {
        'A': 8,   # 序号
        'B': 12,  # 日期
        'C': 15,  # 归属负责人
        'D': 20,  # 归属项目/分类
        'E': 30,  # 摘要描述
        'F': 12,  # 收入金额
        'G': 12,  # 支出金额
        'H': 12,  # 余额
        'I': 20   # 备注
    }
    for col_letter, width in column_widths.items():
        ws.column_dimensions[col_letter].width = width
    
    # 保存到BytesIO
    from io import BytesIO
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    
    # 生成文件名
    filename = f"{account_name}_{year}年{month}月财务报表.xlsx"
    
    # 修复：使用URL编码处理文件名
    from urllib.parse import quote
    encoded_filename = quote(filename, safe='')
    
    # 添加缓存控制头
    response = Response(
        buffer,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_filename}",
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )
    
    return response

# 添加获取报表数据的辅助函数
def get_report_data(account_id, year, month):
    from datetime import datetime, timedelta
    from .models import Income, Expense
    
    # 计算上个月的最后一天（即本月的期初日期）
    first_day_of_month = datetime(year, month, 1)
    last_day_of_prev_month = first_day_of_month - timedelta(days=1)
    prev_year = last_day_of_prev_month.year
    prev_month = last_day_of_prev_month.month
    
    # 获取期初余额（上个月余额）
    # 查询该账户在指定年月之前的所有收入和支出
    prev_incomes = Income.query.filter(
        Income.company_account_id == account_id,
        Income.date < first_day_of_month
    ).all()
    
    prev_expenses = Expense.query.filter(
        Expense.company_account_id == account_id,
        Expense.date < first_day_of_month
    ).all()
    
    # 计算上个月余额
    starting_balance = 0.0
    for income in prev_incomes:
        starting_balance += income.amount
    for expense in prev_expenses:
        starting_balance -= expense.amount
    
    # 获取本月记录
    incomes = Income.query.filter(
        Income.company_account_id == account_id,
        db.extract('year', Income.date) == year,
        db.extract('month', Income.date) == month
    ).order_by(Income.date.asc()).all()
    
    expenses = Expense.query.filter(
        Expense.company_account_id == account_id,
        db.extract('year', Expense.date) == year,
        db.extract('month', Expense.date) == month
    ).order_by(Expense.date.asc()).all()
    
    # 合并记录并按日期排序
    records = []
    for income in incomes:
        records.append({
            'type': 'income',
            'date': income.date,
            'responsible_person': income.responsible_person,
            'project_or_category': income.project_or_category,
            'summary': income.summary,
            'amount': income.amount,
            'remark': income.remark
        })
    
    for expense in expenses:
        records.append({
            'type': 'expense',
            'date': expense.date,
            'responsible_person': expense.responsible_person,
            'project_or_category': expense.project_or_category,
            'summary': expense.summary,
            'amount': expense.amount,
            'remark': expense.remark
        })
    
    # 按日期排序
    records.sort(key=lambda r: r['date'])
    
    # 计算余额（从期初余额开始累加）
    balance = starting_balance
    for record in records:
        if record['type'] == 'income':
            balance += record['amount']
        else:
            balance -= record['amount']
        record['balance'] = balance
    
    # 返回期初余额和记录
    return starting_balance, records


@bp.route('/payment_plans')
@login_required
@permission_required('view')
def payment_plans():
    """显示所有公司账户的付款计划"""
    # 获取筛选参数
    payment_item = request.args.get('payment_item', '').strip()
    status = request.args.get('status', '')
    
    # 构建基础查询
    query = PaymentPlan.query
    
    # 应用项目筛选
    if payment_item:
        query = query.filter(PaymentPlan.payment_item.ilike(f'%{payment_item}%'))
    
    # 应用状态筛选
    if status in ['planned', 'pending', 'paid']:
        query = query.filter_by(status=status)
    
    # 排序并获取结果
    # payment_plans = query.order_by(PaymentPlan.date.desc()).all()

    # 按付款项目排序
    payment_plans = query.order_by(PaymentPlan.payment_item).all()
    
    # 计算总金额
    total_apply_amount = sum(plan.apply_amount for plan in payment_plans)
    total_paid_amount = sum(plan.paid_amount for plan in payment_plans)
    total_remaining_amount = sum(plan.remaining_amount for plan in payment_plans)
    
    # 获取当前日期
    current_date = datetime.now().strftime('%Y-%m-%d')
    
    # 获取所有公司账户列表
    company_accounts = CompanyAccount.query.all()
    
    # 获取当前选中的公司账户
    selected_company_account_id = session.get('selected_company_account_id')
    selected_company_account = CompanyAccount.query.get(selected_company_account_id) if selected_company_account_id else None
    
    return render_template('payment_plans/list.html', 
                           payment_plans=payment_plans, 
                           total_apply_amount=total_apply_amount, 
                           total_paid_amount=total_paid_amount, 
                           total_remaining_amount=total_remaining_amount,
                           current_date=current_date,
                           company_accounts=company_accounts,
                           selected_company_account=selected_company_account,
                           filter_payment_item=payment_item,  # 传递筛选值给模板
                           filter_status=status)              # 传递筛选值给模板


@bp.route('/payment_plans/add', methods=['GET', 'POST'])
@login_required
@permission_required('edit')
def add_payment_plan():
    selected_company_account_id = session.get('selected_company_account_id')
    if not selected_company_account_id:
        flash('请先选择公司账户', 'danger')
        return redirect(url_for('main.index'))
    
    selected_company_account = CompanyAccount.query.get(selected_company_account_id)
    company_accounts = CompanyAccount.query.all()
    form = PaymentPlanForm()
    
    # 设置下拉选项
    form.company_account_id.choices = [(account.id, f"{account.name} ({account.account_number})") for account in company_accounts]

    if form.validate_on_submit():
        # 使用表单中的隐藏字段值
        remaining_amount = float(form.remaining_amount.data)
        status = form.status.data
        
        # 自动设置状态
        if form.paid_amount.data == 0:
            status = 'planned'
        elif remaining_amount == 0:
            status = 'paid'
        else:
            status = 'pending'
        
        # 创建并提交付款计划
        payment_plan = PaymentPlan(
            date=form.date.data,
            applicant=form.applicant.data,
            payment_item=form.payment_item.data,
            payee=form.payee.data,
            loan_reason=form.loan_reason.data,
            apply_amount=form.apply_amount.data,
            paid_amount=form.paid_amount.data,
            remaining_amount=form.remaining_amount.data,  
            payment_time=form.payment_time.data,
            status=form.status.data,
            company_account_id=form.company_account_id.data
        )
        
        try:
            db.session.add(payment_plan)
            db.session.commit()
            flash('付款计划添加成功', 'success')
            return redirect(url_for('main.payment_plans'))
        except Exception as e:
            db.session.rollback()
            flash(f'添加付款计划失败: {str(e)}', 'danger')
    else:
        if form.errors:
            for field, errors in form.errors.items():
                for error in errors:
                    flash(f"{getattr(form, field).label.text}: {error}", 'danger')
    return render_template('payment_plans/add.html', 
                           form=form, 
                           company_accounts=company_accounts,
                           selected_company_account=selected_company_account)

@bp.route('/payment_plans/<int:plan_id>/edit', methods=['GET', 'POST'])
@login_required
@permission_required('edit')
def edit_payment_plan(plan_id):
    payment_plan = PaymentPlan.query.get_or_404(plan_id)
    form = PaymentPlanForm(obj=payment_plan)
    
    company_accounts = CompanyAccount.query.all()
    # 修复：使用正确的字段名 company_account_id
    form.company_account_id.choices = [(a.id, f"{a.name} ({a.account_number})") for a in company_accounts]

    if form.validate_on_submit():
        try:
            # 自动计算剩余金额
            remaining_amount = form.apply_amount.data - form.paid_amount.data
            
            # 自动设置状态
            if form.paid_amount.data == 0:
                status = 'planned'
            elif remaining_amount == 0:
                status = 'paid'
            else:
                status = 'pending'
            
            # 更新付款计划对象
            form.populate_obj(payment_plan)
            # 确保更新剩余金额和状态
            payment_plan.remaining_amount = remaining_amount
            payment_plan.status = status
            
            db.session.commit()
            flash('付款计划更新成功', 'success')
            return redirect(url_for('main.payment_plans'))
        except Exception as e:
            db.session.rollback()
            flash(f'更新付款计划失败: {str(e)}', 'danger')
    
    # 获取当前选择的公司账户（用于导航栏显示）
    selected_company_account_id = session.get('selected_company_account_id')
    selected_company_account = CompanyAccount.query.get(selected_company_account_id) if selected_company_account_id else None
    
    return render_template('payment_plans/edit.html', 
                          form=form, 
                          payment_plan=payment_plan, 
                          company_accounts=company_accounts,
                          selected_company_account=selected_company_account)

@bp.route('/payment_plans/<int:plan_id>/delete', methods=['POST'])
@login_required
@permission_required('edit')
def delete_payment_plan(plan_id):
    payment_plan = PaymentPlan.query.get_or_404(plan_id)
    try:
        db.session.delete(payment_plan)
        db.session.commit()
        flash('付款计划删除成功', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'删除付款计划失败: {str(e)}', 'danger')
    return redirect(url_for('main.payment_plans'))

@bp.route('/payment_plans/<int:plan_id>/view')
@login_required
def view_payment_plan(plan_id):
    payment_plan = PaymentPlan.query.get_or_404(plan_id)
    return render_template('payment_plans/view.html', payment_plan=payment_plan)

@bp.route('/payment_plans/export')
@login_required
@permission_required('view')
def export_payment_plans():
    """导出付款计划数据到Excel"""
    # 获取筛选参数
    payment_item = request.args.get('payment_item', '').strip()
    status = request.args.get('status', '')
    
    # 构建查询
    query = PaymentPlan.query
    
    # 应用筛选条件
    if payment_item:
        query = query.filter(PaymentPlan.payment_item.ilike(f'%{payment_item}%'))
    if status in ['planned', 'pending', 'paid']:
        query = query.filter_by(status=status)
    
    # 获取数据并排序
    payment_plans = query.order_by(PaymentPlan.date.desc()).all()
    
    # 创建Excel工作簿
    wb = Workbook()
    ws = wb.active
    ws.title = "付款计划总表"
    
    # 添加标题行
    title_row = "付款计划总表"
    ws.append([title_row])
    ws.merge_cells('A1:K1')  # 合并11列
    title_cell = ws['A1']
    title_cell.font = Font(bold=True, size=14)
    title_cell.alignment = Alignment(horizontal='center')
    
    # 添加表头
    headers = [
        '日期', '申请人', '付款项目', '付款账户', '收款人', '借款原因', 
        '申请金额', '已付款', '剩余未付款', '付款时间', '状态'
    ]
    ws.append(headers)
    
    # 设置表头样式
    header_font = Font(bold=True)
    header_alignment = Alignment(horizontal='center')
    thin_border = Border(
        left=Side(style='thin'), 
        right=Side(style='thin'), 
        top=Side(style='thin'), 
        bottom=Side(style='thin')
    )
    
    for col in range(1, len(headers) + 1):
        cell = ws.cell(row=2, column=col)
        cell.font = header_font
        cell.alignment = header_alignment
        cell.border = thin_border
    
    # 填充数据
    for plan in payment_plans:
        # 状态文本转换
        status_text = ''
        if plan.status == 'paid':
            status_text = '已支付'
        elif plan.status == 'pending':
            status_text = '待支付'
        else:
            status_text = '未支付'
        
        row = [
            plan.date.strftime('%Y-%m-%d'),
            plan.applicant,
            plan.payment_item,
            plan.company_account.name,
            plan.payee,
            plan.loan_reason,
            plan.apply_amount,
            plan.paid_amount,
            plan.remaining_amount,
            plan.payment_time.strftime('%Y-%m-%d') if plan.payment_time else '',
            status_text
        ]
        ws.append(row)
    
    # 设置列宽
    column_widths = {
        'A': 12,  # 日期
        'B': 10,  # 申请人
        'C': 20,  # 付款项目
        'D': 20,  # 付款账户
        'E': 15,  # 收款人
        'F': 30,  # 借款原因
        'G': 12,  # 申请金额
        'H': 12,  # 已付款
        'I': 12,  # 剩余未付款
        'J': 12,  # 付款时间
        'K': 10   # 状态
    }
    
    for col_letter, width in column_widths.items():
        ws.column_dimensions[col_letter].width = width
    
    # +++ 设置金额列的数字格式 +++
    # 获取数据行范围
    start_row = 3  # 数据从第3行开始（第1行标题，第2行表头）
    end_row = start_row + len(payment_plans) - 1
    
    # 申请金额列 (G列)
    for row in range(start_row, end_row + 1):
        cell = ws.cell(row=row, column=7)  # 第7列是G列
        if isinstance(cell.value, (int, float)):
            cell.number_format = '#,##0.00'
    
    # 已付款列 (H列)
    for row in range(start_row, end_row + 1):
        cell = ws.cell(row=row, column=8)  # 第8列是H列
        if isinstance(cell.value, (int, float)):
            cell.number_format = '#,##0.00'
    
    # 剩余未付款列 (I列)
    for row in range(start_row, end_row + 1):
        cell = ws.cell(row=row, column=9)  # 第9列是I列
        if isinstance(cell.value, (int, float)):
            cell.number_format = '#,##0.00'
    
    # 生成文件名（包含当前日期）
    current_date = datetime.now().strftime('%Y%m%d')
    filename = f"付款计划总表_{current_date}.xlsx"
    
    # 保存到BytesIO
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    
    # URL编码文件名
    encoded_filename = quote(filename, safe='')
    
    # 返回Excel文件
    return Response(
        buffer,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_filename}",
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )

@bp.route('/export-all-reports')
@login_required
def export_all_reports():
    # 获取请求参数
    year = int(request.args.get('year', datetime.now().year))
    month = int(request.args.get('month', datetime.now().month))
    
    # 创建Excel工作簿
    wb = Workbook()
    
    # 获取所有公司账户
    company_accounts = CompanyAccount.query.all()
    
    # 为每个账户创建一个工作表
    for account in company_accounts:
        # 创建工作表，使用账户名称作为表名（限制31字符以内）
        ws = wb.create_sheet(title=account.name[:31])
        
        # 获取该账户的报表数据
        start_date = datetime(year, month, 1)
        if month == 12:
            end_date = datetime(year + 1, 1, 1) - timedelta(days=1)
        else:
            end_date = datetime(year, month + 1, 1) - timedelta(days=1)
        
        # 查询收入和支出记录
        income_records = Income.query.filter(
            Income.company_account_id == account.id,
            Income.date >= start_date,
            Income.date <= end_date
        ).order_by(Income.date).all()
        
        expense_records = Expense.query.filter(
            Expense.company_account_id == account.id,
            Expense.date >= start_date,
            Expense.date <= end_date
        ).order_by(Expense.date).all()
        
        # 合并并排序所有记录
        all_records = []
        for income in income_records:
            all_records.append({
                'date': income.date,
                'type': 'income',
                'amount': income.amount,
                'responsible_person': income.responsible_person,
                'project_or_category': income.project_or_category,
                'summary': income.summary,
                'remark': income.remark
            })
        
        for expense in expense_records:
            all_records.append({
                'date': expense.date,
                'type': 'expense',
                'amount': expense.amount,
                'responsible_person': expense.responsible_person,
                'project_or_category': expense.project_or_category,
                'summary': expense.summary,
                'remark': expense.remark
            })
        
        # 按日期排序
        all_records.sort(key=lambda x: x['date'])
        
        # 计算期初余额（当月第一天之前的余额）
        prev_month_end = start_date - timedelta(days=1)
        prev_income = db.session.query(func.sum(Income.amount)).filter(
            Income.company_account_id == account.id,
            Income.date <= prev_month_end
        ).scalar() or 0
        
        prev_expense = db.session.query(func.sum(Expense.amount)).filter(
            Expense.company_account_id == account.id,
            Expense.date <= prev_month_end
        ).scalar() or 0
        
        starting_balance = prev_income - prev_expense
        
        # 写入表头
        headers = ['序号', '日期', '归属负责人', '归属项目/分类', '摘要描述', '收入金额', '支出金额', '余额', '备注']
        for col, header in enumerate(headers, 1):
            ws.cell(row=1, column=col).value = header
            ws.cell(row=1, column=col).font = Font(bold=True)
        
        # 写入期初余额
        ws.cell(row=2, column=1).value = 1
        ws.cell(row=2, column=2).value = start_date.strftime('%Y.%m.%d')
        ws.cell(row=2, column=5).value = '期初余额：'
        ws.cell(row=2, column=8).value = round(starting_balance, 2)
        
        # 写入记录数据
        current_balance = starting_balance
        total_income = 0
        total_expense = 0
        
        for i, record in enumerate(all_records, 3):
            current_balance += record['amount'] if record['type'] == 'income' else -record['amount']
            
            if record['type'] == 'income':
                total_income += record['amount']
            else:
                total_expense += record['amount']
            
            ws.cell(row=i, column=1).value = i - 1
            ws.cell(row=i, column=2).value = record['date'].strftime('%Y.%m.%d')
            ws.cell(row=i, column=3).value = record['responsible_person']
            ws.cell(row=i, column=4).value = record['project_or_category']
            ws.cell(row=i, column=5).value = record['summary']
            ws.cell(row=i, column=6).value = round(record['amount'], 2) if record['type'] == 'income' else ''
            ws.cell(row=i, column=7).value = round(record['amount'], 2) if record['type'] == 'expense' else ''
            ws.cell(row=i, column=8).value = round(current_balance, 2)
            ws.cell(row=i, column=9).value = record['remark']
        
        # 调整列宽
        for col in range(1, 10):
            ws.column_dimensions[get_column_letter(col)].width = 15
        
        # 写入汇总信息
        summary_row = len(all_records) + 5
        ws.cell(row=summary_row, column=5).value = '本月实际收、发放汇总'
        ws.cell(row=summary_row, column=6).value = round(total_income, 2)
        ws.cell(row=summary_row, column=7).value = round(total_expense, 2)
        ws.cell(row=summary_row, column=8).value = round(current_balance, 2)
        
        summary_row += 1
        ws.cell(row=summary_row, column=5).value = '收入总额 / 支出总额 / 余额'
        ws.cell(row=summary_row, column=6).value = round(total_income, 2)
        ws.cell(row=summary_row, column=7).value = round(total_expense, 2)
        ws.cell(row=summary_row, column=8).value = round(current_balance, 2)
    
    # 删除默认创建的第一个工作表
    if 'Sheet' in wb.sheetnames:
        del wb['Sheet']
    
    # 保存到内存并返回
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    
    filename = f"所有账户报表_{year}年{month}月.xlsx"
    return Response(
        buffer,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-disposition": f"attachment; filename*=UTF-8''{quote(filename)}"}
    )