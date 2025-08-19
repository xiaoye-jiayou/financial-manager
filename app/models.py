from .database import db
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
import logging
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

logger = logging.getLogger(__name__)

class PaymentPlan(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False)
    applicant = db.Column(db.String(100), nullable=False)
    payment_item = db.Column(db.String(200), nullable=False)
    payee = db.Column(db.String(200), nullable=False)
    loan_reason = db.Column(db.Text)
    apply_amount = db.Column(db.Float, nullable=False)
    paid_amount = db.Column(db.Float, default=0)
    remaining_amount = db.Column(db.Float, nullable=False)
    payment_time = db.Column(db.Date)
    status = db.Column(db.String(20), nullable=False)
    company_account_id = db.Column(db.Integer, db.ForeignKey('company_account.id'), nullable=False)
    @staticmethod
    def validate_amounts(apply_amount, paid_amount, remaining_amount):
        """验证金额关系是否合理"""
        expected_remaining = apply_amount - paid_amount
        # 允许0.01以内的舍入误差
        return abs(expected_remaining - remaining_amount) < 0.01

class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255))
    role = db.Column(db.String(20), nullable=False)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def has_permission(self, permission):
        if self.role == 'admin':
            return True
        permissions = {
            'user': ['view'],
            'accountant': ['view', 'edit']
        }
        return permission in permissions.get(self.role, [])

    def can_view_income(self):
        return self.has_permission('view')

    def can_edit_income(self):
        return self.has_permission('edit')

    def can_view_expense(self):
        return self.has_permission('view')

    def can_edit_expense(self):
        return self.has_permission('edit')

    def can_view_payment_plans(self):
        return self.has_permission('view') or self.role == 'accountant'
    
    def can_edit_payment_plans(self):
        return self.has_permission('edit') or self.role == 'accountant'

    @staticmethod
    def get_all():
        return User.query.all()

    @staticmethod
    def get_by_email(email):
        return User.query.filter_by(email=email).first()

    @staticmethod
    def create(name, email, password, role):
        try:
            existing_user = User.query.filter_by(email=email).first()
            if existing_user:
                return False, '该邮箱已被注册'
            user = User(name=name, email=email, role=role)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            return True, None
        except IntegrityError as e:
            db.session.rollback()
            if "UNIQUE constraint failed: user.email" in str(e):
                return False, '该邮箱已被注册'
            return False, '数据库错误'
        except Exception as e:
            db.session.rollback()
            logger.error(f"创建用户失败: {str(e)}")
            return False, '服务器错误'

class Income(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    amount = db.Column(db.Float, nullable=False)
    date = db.Column(db.Date, nullable=False)
    responsible_person = db.Column(db.String(100), nullable=False)
    project_or_category = db.Column(db.String(100), nullable=False)
    summary = db.Column(db.String(200), nullable=False)
    remark = db.Column(db.Text)
    company_account_id = db.Column(db.Integer, db.ForeignKey('company_account.id'))
    company_account = db.relationship('CompanyAccount', backref=db.backref('incomes', lazy='dynamic'))

    @staticmethod
    def get_all():
        return Income.query.all()

    @staticmethod
    def create(date, responsible_person, project_or_category, summary, remark, amount, company_account_id):
        try:
            income = Income(
                date=date,
                responsible_person=responsible_person,
                project_or_category=project_or_category,
                summary=summary,
                remark=remark,
                amount=amount,
                company_account_id=company_account_id
            )
            db.session.add(income)
            db.session.commit()
            return income  # 返回创建的对象
        except Exception as e:
            db.session.rollback()
            import traceback
            print(traceback.format_exc())  # 打印详细的错误堆栈信息
            logger.error(f"创建收入记录失败: {str(e)}")
            return None  # 明确返回 None

    @staticmethod
    def get_monthly_total(account_id=None):
        query = db.session.query(
            func.DATE_FORMAT(Income.date, '%Y-%m').label('month'),
            func.sum(Income.amount).label('total')
        )
        
        if account_id:
            query = query.filter_by(company_account_id=account_id)
            
        results = query.group_by(func.DATE_FORMAT(Income.date, '%Y-%m')).all()
        return [{'month': r[0], 'total': r[1] or 0.0} for r in results]

class Expense(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    amount = db.Column(db.Float, nullable=False)
    date = db.Column(db.Date, nullable=False)
    responsible_person = db.Column(db.String(100), nullable=False)
    project_or_category = db.Column(db.String(100), nullable=False)
    summary = db.Column(db.String(200), nullable=False)
    remark = db.Column(db.Text)
    company_account_id = db.Column(db.Integer, db.ForeignKey('company_account.id'))
    company_account = db.relationship('CompanyAccount', backref=db.backref('expenses', lazy='dynamic'))

    @staticmethod
    def create(date, responsible_person, project_or_category, summary, remark, amount, company_account_id):
        try:
            expense = Expense(
                date=date,
                responsible_person=responsible_person,
                project_or_category=project_or_category,
                summary=summary,
                remark=remark,
                amount=amount,
                company_account_id=company_account_id
            )
            db.session.add(expense)
            db.session.commit()
            return expense  # 返回创建的对象
        except Exception as e:
            db.session.rollback()
            logger.error(f"创建支出记录失败: {str(e)}")
            return None  # 明确返回 None

    @staticmethod
    def get_monthly_total(account_id=None):
        query = db.session.query(
            func.DATE_FORMAT(Expense.date, '%Y-%m').label('month'),
            func.sum(Expense.amount).label('total')
        )
        
        if account_id:
            query = query.filter_by(company_account_id=account_id)
            
        results = query.group_by(func.DATE_FORMAT(Expense.date, '%Y-%m')).all()
        return [{'month': r[0], 'total': r[1] or 0.0} for r in results]

class CompanyAccount(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    account_number = db.Column(db.String(50), nullable=False)
    bank_name = db.Column(db.String(100), nullable=True)  # 新增银行名称字段
    payment_plans = db.relationship('PaymentPlan', backref='company_account', lazy=True)

    @staticmethod
    def create(name, account_number, bank_name):
        try:
            account = CompanyAccount(name=name, 
                                    account_number=account_number, 
                                    bank_name=bank_name)
            db.session.add(account)
            db.session.commit()
            logger.info(f"公司账户添加成功")
            return True
        except Exception as e:
            logger.error(f"创建公司账户失败: {str(e)}")
            db.session.rollback()
            return False
        
    def current_balance(self):
        """计算当前账户余额"""
        total_income = Income.query.filter_by(
            company_account_id=self.id
        ).with_entities(func.sum(Income.amount)).scalar() or 0.0
        
        total_expense = Expense.query.filter_by(
            company_account_id=self.id
        ).with_entities(func.sum(Expense.amount)).scalar() or 0.0
        
        return total_income - total_expense