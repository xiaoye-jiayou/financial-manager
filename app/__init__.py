import os
import datetime
import logging
from flask import Flask, jsonify, session

from app.models import CompanyAccount
from .database import db
from flask_migrate import Migrate
from .config import Config
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect  # 仅导入 CSRFProtect

login_manager = LoginManager()
login_manager.login_view = 'main.login'

def create_app():
    basedir = os.path.abspath(os.path.dirname(__file__))
    
    # 计算正确的模板路径和静态路径
    frontend_dir = os.path.join(basedir, '..', 'frontend')
    template_dir = os.path.join(frontend_dir, 'templates')
    static_dir = os.path.join(frontend_dir, 'static')
    
    print(f"模板路径: {template_dir}")
    print(f"静态文件路径: {static_dir}")

    # 添加路径验证
    print(f"模板路径存在: {os.path.exists(template_dir)}")
    print(f"静态路径存在: {os.path.exists(static_dir)}")
    
    # 检查静态文件夹内容
    if os.path.exists(static_dir):
        print(f"静态文件夹内容: {os.listdir(static_dir)}")
    
    app = Flask(__name__, template_folder=template_dir, static_folder=static_dir)

    app.config.from_object(Config)

    app.config['SECRET_KEY'] = os.environ['SECRET_KEY']
    app.config['WTF_CSRF_ENABLED'] = False  # 禁用 CSRF 保护

    db.init_app(app)
    migrate = Migrate(app, db)
    login_manager.init_app(app)
    # 移除 CSRF 保护实例的初始化
    # csrf = CSRFProtect()  # 初始化 CSRF 保护实例
    # csrf.init_app(app)

    # 日志配置
    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger(__name__)

    # 全局错误处理
    @app.errorhandler(500)
    def internal_server_error(e):
        logger.error(f"Internal Server Error: {str(e)}")
        return jsonify({"error": "Internal Server Error"}), 500
    
    @app.context_processor
    def inject_common_data():
        common_data = {}
        try:
            # 获取所有公司账户
            common_data['company_accounts'] = CompanyAccount.query.order_by(CompanyAccount.id).all()
            # 获取当前选中的公司账户
            selected_company_account_id = session.get('selected_company_account_id')
            if selected_company_account_id:
                common_data['selected_company_account'] = CompanyAccount.query.get(selected_company_account_id)
            else:
                common_data['selected_company_account'] = None

            common_data['datetime'] = datetime.datetime

        except Exception as e:
            app.logger.error(f"上下文处理器出错: {str(e)}")
            common_data['company_accounts'] = []
            common_data['selected_company_account'] = None
        return common_data


    from . import routes
    app.register_blueprint(routes.bp)

    # 在应用创建后初始化数据库并创建默认用户
    with app.app_context():
        db.create_all()
        create_default_users()
    
    return app

def create_default_users():
    from .models import User
    # 如果用户表为空，创建默认管理员用户
    if not User.query.first():
        admin_email = "admin@example.com"
        admin_password = "admin123"
        if not User.get_by_email(admin_email):
            success, message = User.create(
                name="管理员",
                email=admin_email,
                password=admin_password,
                role="admin"
            )
            if success:
                print(f"默认管理员已创建，邮箱: {admin_email}，密码: {admin_password}")
            else:
                print(f"创建默认管理员失败: {message}")

@login_manager.user_loader
def load_user(user_id):
    from .models import User
    return User.query.get(int(user_id))