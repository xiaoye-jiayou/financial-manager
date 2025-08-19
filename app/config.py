import os
from dotenv import load_dotenv

# 加载环境变量
load_dotenv()

class Config:
    # 强制要求设置SECRET_KEY
    SECRET_KEY = os.environ['SECRET_KEY']
    SQLALCHEMY_DATABASE_URI = f"mysql+pymysql://{os.environ['MYSQL_USER']}:{os.environ['MYSQL_PASSWORD']}@{os.environ['MYSQL_HOST']}:{os.environ.get('MYSQL_PORT', '3307')}/{os.environ['MYSQL_DB']}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False