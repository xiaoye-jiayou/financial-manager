import logging
from functools import wraps
from flask import redirect, url_for, flash, current_app, request
from flask_login import current_user

# 配置日志
logger = logging.getLogger(__name__)

def role_required(*role_names):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                flash('请先登录', 'danger')
                return redirect(url_for('main.login'))
            if current_user.role not in role_names:
                flash('您没有访问此页面的权限', 'danger')
                return redirect(url_for('main.index'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator




def permission_required(permission):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                flash('请先登录', 'danger')
                return redirect(url_for('main.login'))
            if not current_user.has_permission(permission):
                # 添加权限检查日志
                logger.warning(f"用户 {current_user.id} 尝试访问未授权的页面: {request.path}")
                flash('您没有足够的权限执行此操作', 'danger')
                print(f"用户 {current_user.id} 没有 {permission} 权限，访问 {request.path} 被拒绝")  # 打印权限验证信息
                return redirect(url_for('main.index'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

def log_db_operation(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        try:
            result = func(*args, **kwargs)
            logger.info(f"数据库操作成功: {func.__name__}")
            return result
        except Exception as e:
            logger.error(f"数据库操作失败: {func.__name__} - {str(e)}")
            raise
    return wrapper