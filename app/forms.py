import logging
from flask_wtf import FlaskForm
from pyparsing import Regex
from wtforms import StringField, PasswordField, BooleanField, SelectField, SubmitField, FloatField, DateField, TextAreaField,HiddenField
from wtforms.validators import DataRequired, Email, Length, EqualTo,Regexp
from .models import CompanyAccount





class LoginForm(FlaskForm):
    email = StringField('邮箱', validators=[DataRequired(), Email()])
    password = PasswordField('密码', validators=[DataRequired(), Length(min=6)])
    remember = BooleanField('记住我')
    submit = SubmitField('登录')

class RegistrationForm(FlaskForm):
    name = StringField('姓名', validators=[DataRequired()])
    email = StringField('邮箱', validators=[DataRequired(), Email()])
    # 统一密码策略：至少8位，包含字母和数字
    password = PasswordField('密码', validators=[
        DataRequired(), 
        Length(min=8, message='密码长度至少8位'),
        Regexp(r'^(?=.*[A-Za-z])(?=.*\d)[A-Za-z\d]{8,}$', 
               message='密码需包含字母和数字')
    ])
    confirm_password = PasswordField('确认密码', validators=[
        DataRequired(), 
        EqualTo('password', message='两次输入的密码不一致')
    ])
    role = SelectField('角色', choices=[('user', '普通用户'), ('accountant', '会计'), ('admin', '管理员')])
    submit = SubmitField('注册')

class UserEditForm(FlaskForm):
    name = StringField('姓名', validators=[DataRequired()])
    email = StringField('邮箱', validators=[DataRequired(), Email()])
    role = SelectField('角色', choices=[('user', '普通用户'), ('accountant', '会计'), ('admin', '管理员')])
    submit = SubmitField('更新用户')

class ProfileForm(FlaskForm):
    name = StringField('姓名', validators=[DataRequired()])
    email = StringField('邮箱', validators=[DataRequired(), Email()])
    submit = SubmitField('保存')

class SettingsForm(FlaskForm):
    # 个人资料部分
    name = StringField('姓名', validators=[DataRequired()])
    email = StringField('邮箱', validators=[DataRequired(), Email()])
    
    # 密码修改部分（需验证当前密码）
    current_password = PasswordField('当前密码', validators=[DataRequired()])
    new_password = PasswordField('新密码', validators=[
        DataRequired(), 
        Length(min=8, message='密码长度至少8位'),
        Regexp(r'^(?=.*[A-Za-z])(?=.*\d)[A-Za-z\d]{8,}$', 
               message='密码需包含字母和数字')
    ])
    confirm_password = PasswordField('确认新密码', validators=[
        DataRequired(), 
        EqualTo('new_password', message='两次输入的密码不一致')
    ])
    
    submit = SubmitField('保存设置')

class IncomeForm(FlaskForm):
    amount = FloatField('金额', validators=[DataRequired()])
    date = DateField('日期', format='%Y-%m-%d', validators=[DataRequired()],
                     render_kw={"type": "date"})
    responsible_person = StringField('归属负责人', validators=[DataRequired()])
    project_or_category = StringField('归属项目/分类', validators=[DataRequired()])
    summary = StringField('摘要概括', validators=[DataRequired()])
    remark = TextAreaField('备注')
    company_account_id = SelectField('公司账户', coerce=int, validators=[DataRequired()])
    submit = SubmitField('提交')

class ExpenseForm(FlaskForm):
    amount = FloatField('金额', validators=[DataRequired()])
    date = DateField('日期', format='%Y-%m-%d', validators=[DataRequired()],
                     render_kw={"type": "date"})  # 确保使用HTML5日期选择器
    responsible_person = StringField('归属负责人', validators=[DataRequired(), Length(max=100)])
    project_or_category = StringField('归属项目/分类', validators=[DataRequired(), Length(max=100)])
    summary = StringField('摘要概括', validators=[DataRequired(), Length(max=200)])
    remark = TextAreaField('备注', validators=[Length(max=500)])
    company_account_id = SelectField('公司账户', coerce=int, validators=[DataRequired()])
    submit = SubmitField('提交')
class CompanyAccountForm(FlaskForm):
    name = StringField('公司名称', validators=[DataRequired()])
    account_number = StringField('账户号码', validators=[DataRequired()])
    bank_name = StringField('银行名称', validators=[DataRequired()])  # 新增字段
    submit = SubmitField('提交')

class PaymentPlanForm(FlaskForm):
    date = DateField('日期', format='%Y-%m-%d', validators=[DataRequired()])
    applicant = StringField('申请人', validators=[DataRequired()])
    payment_item = StringField('付款项目', validators=[DataRequired()])
    company_account_id = SelectField('付款账户', coerce=int, validators=[DataRequired()])
    payee = StringField('收款人', validators=[DataRequired()])
    loan_reason = TextAreaField('借款原因', validators=[DataRequired()])
    apply_amount = FloatField('申请金额', validators=[DataRequired()])
    paid_amount = FloatField('已付款')

    remaining_amount = HiddenField('剩余金额')
    status = HiddenField('状态')
    
    payment_time = DateField('付款时间', format='%Y-%m-%d')
    
    submit = SubmitField('提交')
    

    
    def validate(self, extra_validators=None):
        if not super().validate(extra_validators=extra_validators):
            return False
        
        # 直接计算剩余金额和状态，不依赖前端传递的值
        apply_amount = self.apply_amount.data
        paid_amount = self.paid_amount.data or 0
        
        # 验证已付款金额
        if paid_amount > apply_amount:
            self.paid_amount.errors.append('已付款金额不能大于申请金额')
            return False
            
        # 计算剩余金额
        remaining = apply_amount - paid_amount
        
        # 自动设置状态
        if paid_amount == 0:
            status = 'planned'
        elif remaining == 0:
            status = 'paid'
        else:
            status = 'pending'
        
        # 更新表单字段值
        self.remaining_amount.data = remaining
        self.status.data = status
        
        return True