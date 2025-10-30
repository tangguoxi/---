from flask import Flask, render_template, request, redirect, session, url_for, flash, send_file
from flask_sqlalchemy import SQLAlchemy
from flask_bcrypt import Bcrypt
import os
import base64
import pandas as pd
from io import BytesIO
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from sqlalchemy import func

app = Flask(__name__)
app.secret_key = "diet_health_pro_2025"
app.config['SESSION_COOKIE_HTTPONLY'] = True

# 数据库
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
db_path = os.path.join(BASE_DIR, 'database', 'diet.db')
app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{db_path}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
bcrypt = Bcrypt(app)

# ==================== 模型 ====================
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    age = db.Column(db.Integer)
    gender = db.Column(db.String(10))
    height = db.Column(db.Float)
    weight = db.Column(db.Float)
    target_weight = db.Column(db.Float)

class FoodRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), nullable=False)
    food = db.Column(db.String(50), nullable=False)
    calories = db.Column(db.Integer, nullable=False)
    date = db.Column(db.String(20), nullable=False)

class FoodItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False)
    calories = db.Column(db.Integer, nullable=False)  # 每100g

# ==================== 初始化数据 ====================
with app.app_context():
    db.create_all()
    # 插入默认食物
    if not FoodItem.query.first():
        default_foods = [
            ('米饭', 116), ('鸡蛋', 143), ('苹果', 52), ('香蕉', 89),
            ('牛奶', 54), ('鸡胸肉', 165), ('西兰花', 34), ('面包', 265),
            ('燕麦', 68), ('三文鱼', 208), ('牛排', 250), ('菠菜', 23)
        ]
        for n, c in default_foods:
            db.session.add(FoodItem(name=n, calories=c))
        db.session.commit()

# ==================== 工具函数 ====================
def login_required(f):
    from functools import wraps
    @wraps(f)
    def wrap(*args, **kwargs):
        if 'username' not in session:
            flash("请先登录！", "error")
            return redirect('/login')
        return f(*args, **kwargs)
    return wrap

def calculate_tdee(user):
    if not all([user.age, user.gender, user.height, user.weight]):
        return None, None
    w, h, a = user.weight, user.height, user.age
    g = user.gender.lower()
    if g == '男':
        bmr = 88.362 + (13.397 * w) + (4.799 * h) - (5.677 * a)
    else:
        bmr = 447.593 + (9.247 * w) + (3.098 * h) - (4.330 * a)
    tdee = bmr * 1.55  # 中度活动
    return round(bmr, 1), round(tdee, 0)

# ==================== 路由 ====================
@app.route('/')
def index():
    if 'username' not in session:
        return render_template('index.html')
    user = User.query.filter_by(username=session['username']).first()
    records = FoodRecord.query.filter_by(username=session['username']).all()
    total_days = len(set(r.date for r in records))
    avg_cal = sum(r.calories for r in records) // max(1, len(records))
    bmi = round(user.weight / ((user.height/100)**2), 1) if user.height and user.weight else 0
    return render_template('index.html',
                           total_days=total_days,
                           avg_calories=avg_cal,
                           bmi=bmi)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        u = request.form['username'].strip()
        p = request.form['password']
        if User.query.filter_by(username=u).first():
            flash("用户名已存在", "error")
            return redirect('/register')
        db.session.add(User(username=u, password=bcrypt.generate_password_hash(p).decode('utf-8')))
        db.session.commit()
        flash("注册成功！请登录", "success")
        return redirect('/login')
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        u = request.form['username'].strip()
        p = request.form['password']
        user = User.query.filter_by(username=u).first()
        if user and bcrypt.check_password_hash(user.password, p):
            session['username'] = u
            flash(f"欢迎回来，{u}！", "success")
            return redirect('/profile' if user.height is None else '/')
        flash("用户名或密码错误", "error")
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('username', None)
    flash("已退出", "success")
    return redirect('/')

@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    user = User.query.filter_by(username=session['username']).first()
    if request.method == 'POST':
        try:
            user.age = int(request.form['age']) if request.form['age'] else None
            user.gender = request.form['gender'].strip() or None
            user.height = float(request.form['height']) if request.form['height'] else None
            user.weight = float(request.form['weight']) if request.form['weight'] else None
            user.target_weight = float(request.form['target_weight']) if request.form['target_weight'] else None
            db.session.commit()
            flash("信息已更新", "success")
        except:
            flash("请输入有效数字", "error")
    bmr, tdee = calculate_tdee(user)
    progress = 0
    if user.weight and user.target_weight:
        if user.weight > user.target_weight:
            lost = user.weight - user.target_weight  # 注意：这里假设当前体重 > 目标，实际需调整
            total = user.weight - user.target_weight
            progress = min(100, int((lost / total) * 100))
        else:
            progress = 100
    return render_template('profile.html', user=user, bmr=bmr, tdee=tdee, progress=progress)

@app.route('/food', methods=['GET', 'POST'])
@login_required
def food():
    foods = FoodItem.query.all()  # 加载所有食物用于选择
    if request.method == 'POST':
        try:
            rec = FoodRecord(
                username=session['username'],
                food=request.form['food'].strip(),
                calories=int(request.form['calories']),
                date=request.form['date']
            )
            db.session.add(rec)
            db.session.commit()
            flash("记录已保存", "success")
        except:
            flash("请填写完整", "error")
        return redirect('/food')
    return render_template('food.html', foods=foods)

@app.route('/api/search_food')
def search_food():
    q = request.args.get('q', '')
    items = FoodItem.query.filter(FoodItem.name.contains(q)).limit(6).all()
    return [{'name': i.name, 'calories': i.calories} for i in items]

@app.route('/add_food', methods=['GET', 'POST'])
@login_required
def add_food():
    if request.method == 'POST':
        name = request.form['name'].strip()
        calories = int(request.form['calories'])
        if FoodItem.query.filter_by(name=name).first():
            flash("食物已存在", "error")
            return redirect('/add_food')
        db.session.add(FoodItem(name=name, calories=calories))
        db.session.commit()
        flash("食物已添加", "success")
        return redirect('/add_food')
    return render_template('add_food.html')

@app.route('/records')
@login_required
def records():
    recs = FoodRecord.query.filter_by(username=session['username'])\
               .order_by(FoodRecord.date.desc()).all()
    return render_template('records.html', records=recs)

@app.route('/stats')
@login_required
def stats():
    res = db.session.query(
        FoodRecord.date,
        func.sum(FoodRecord.calories).label('total')
    ).filter_by(username=session['username'])\
     .group_by(FoodRecord.date)\
     .order_by(FoodRecord.date).all()
    return render_template('stats.html', stats=res)

@app.route('/bmi')
@login_required
def bmi():
    user = User.query.filter_by(username=session['username']).first()
    if not user.height or not user.weight:
        flash("请先填写身高体重", "error")
        return redirect('/profile')
    h = user.height / 100
    bmi_val = round(user.weight / (h * h), 2)
    if bmi_val < 18.5:
        status, img = "偏瘦", "underweight.png"  # 使用你的图片
    elif bmi_val < 23:
        status, img = "正常", "normal.png"  # 如果缺少，用默认
    elif bmi_val < 27.5:
        status, img = "超重", "overweight.png"  # 如果缺少，用默认
    else:
        status, img = "肥胖", "obese.png"  # 如果缺少，用默认
    return render_template('bmi.html', bmi=bmi_val, status=status, img=img)

@app.route('/trend')
@login_required
def trend():
    res = db.session.query(
        FoodRecord.date,
        func.sum(FoodRecord.calories).label('total')
    ).filter_by(username=session['username'])\
     .group_by(FoodRecord.date)\
     .order_by(FoodRecord.date).all()
    if not res:
        flash("暂无记录", "error")
        return redirect('/')
    dates = [r.date for r in res]
    totals = [r.total for r in res]
    plt.figure(figsize=(10,6))
    plt.plot(dates, totals, marker='o', color='#667eea', linewidth=2)
    plt.title('每日热量趋势', fontsize=16)
    plt.xlabel('日期'); plt.ylabel('热量 (kcal)')
    plt.grid(True, alpha=0.3); plt.xticks(rotation=45)
    plt.tight_layout()
    buf = BytesIO()
    plt.savefig(buf, format='png', dpi=150)
    buf.seek(0); plt.close()
    img_data = base64.b64encode(buf.getvalue()).decode()
    return render_template('trend.html', img_data=img_data)

@app.route('/export')
@login_required
def export():
    recs = FoodRecord.query.filter_by(username=session['username']).all()
    data = [{'食物': r.food, '热量': r.calories, '日期': r.date} for r in recs]
    df = pd.DataFrame(data)
    out = BytesIO()
    df.to_excel(out, index=False)
    out.seek(0)
    return send_file(out, download_name='饮食记录.xlsx', as_attachment=True)

if __name__ == '__main__':
    app.run(debug=True)