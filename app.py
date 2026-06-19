# coding: utf-8
from datetime import datetime
import os
import random
from flask import (
    Flask,
    render_template,
    request,
    redirect,
    flash,
    jsonify,
    url_for
)
# データベース操作のためのSQLAlchemyをインポート
from flask_sqlalchemy import SQLAlchemy
# パスワードのハッシュ化と検証のための関数をインポート
from werkzeug.security import generate_password_hash, check_password_hash
# ファイル名を安全にクレンジングする関数をインポート
from werkzeug.utils import secure_filename
# ログイン管理のためのFlask-Loginをインポート
from flask_login import (
    LoginManager,
    UserMixin,
    login_user,
    logout_user,
    login_required,
    current_user
)

# Flaskアプリケーションの初期化
app = Flask(__name__)

# アプリケーションの設定
app.config["SECRET_KEY"] = "line-chat-secret-key"
# データベースのURIを設定（SQLiteを使用）
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///chat.db"
# SQLAlchemyのイベントシステムを無効化（パフォーマンス向上のため）
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# 画像アップロード先の設定（static/avatars を共用）
UPLOAD_FOLDER = "static/avatars"
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

# SQLAlchemyとFlask-Loginの初期化
db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)

# ログインが必要なページにアクセスした際のリダイレクト先を設定
login_manager.login_view = "login"

# ------------------
# 1. Userテーブル
# ------------------
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    # ユーザー名は重複不可、空であってはならない
    username = db.Column(db.String(100), unique=True, nullable=False)
    # パスワードは空であってはならない
    password = db.Column(db.String(100), nullable=False)
    # アイコン画像（デフォルトは default.png）
    avatar = db.Column(db.String(255), default="default.png")
    
    # Messageテーブルとのリレーション関係を定義
    messages = db.relationship("Message", backref="user", lazy=True)

# ------------------
# 2. Messageテーブル（重複を解消した単一定義）
# ------------------
class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now)
    edited = db.Column(db.Boolean, default=False)
    # 【画像添付用】画像ファイル名を保存する項目（画像なしも想定して nullable=True）
    image_file = db.Column(db.String(255), nullable=True)

# Flask-Loginがユーザーを識別するための関数
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# ------------------
# 3. ユーザープロフィール
# ------------------
@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        file = request.files.get("avatar")
        if file and file.filename:
            filename = secure_filename(file.filename)
            file.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))
            current_user.avatar = filename
            db.session.commit()
            flash("プロフィール画像を更新しました。", "success")
            return redirect("/chat")
            
    return render_template("profile.html")

# ------------------
# 4. 新規登録
# ------------------
@app.route("/", methods=["GET", "POST"])
def register():
    error = None
    username = ""

    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"].strip()

        if not username:
            error = "ユーザーIDを入力してください"
        elif not password:
            error = "パスワードを入力してください"
        elif User.query.filter_by(username=username).first():
            error = "そのユーザー名は既に登録されています"
        else:
            user = User(
                username=username,
                password=generate_password_hash(password)
            )
            db.session.add(user)
            db.session.commit()
            flash("登録が完了しました。ログインしてください。", "success")
            return redirect("/login")

    return render_template("register.html", error=error, username=username)

# ------------------
# 5. ログイン / ログアウト
# ------------------
@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    username = ""
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]

        if not username:
            error = "ユーザーIDを入力してください"
        elif not password:
            error = "パスワードを入力してください"
        else:
            user = User.query.filter_by(username=username).first()
            if not user or not check_password_hash(user.password, password):
                error = "ユーザーIDまたはパスワードが一致しません。"
            else:
                login_user(user)
                return redirect("/chat")

    return render_template("login.html", error=error, username=username if request.method == "POST" else "")

@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("ログアウトしました。", "success")
    return redirect("/login")

@login_manager.unauthorized_handler
def unauthorized():
    flash("チャットを利用するにはログインが必要です。", "error")
    return redirect("/login")

# ----------------------------
# 6. チャット画面 ＆ メッセージ送信（画像添付・おみくじ対応）
# ----------------------------
@app.route("/chat", methods=["GET", "POST"])
@login_required
def chat():
    if request.method == "POST":
        content = request.form.get("content", "").strip()
        
        # 【画像添付】送信された画像ファイルを取得
        file = request.files.get("image_file")
        image_filename = None

        # 画像が選択されている場合の保存処理
        if file and file.filename:
            image_filename = secure_filename(file.filename)
            file.save(os.path.join(app.config["UPLOAD_FOLDER"], image_filename))

        # 文字または画像のどちらかがあれば送信を許可
        if content or image_filename:
            user_message = Message(
                content=content, 
                user_id=current_user.id,
                image_file=image_filename
            )
            db.session.add(user_message)
            db.session.commit()

            # おみくじBotの自動返信ロジック
            if content == "おみくじ":
                fortunes = [
                    "大吉 🌟 今日はPythonのコードが一発で動く最高のバグフリー日和です！",
                    "中吉 ✨ 困ったときは公式ドキュメントを見るとヒントが見つかりそう。",
                    "小吉 🎵 エラーが出ても焦らずに。一歩ずつ進めば大丈夫！",
                    "吉 👍 良いアイデアがひらめくかも。開発が捗る一日になります。"
                ]
                result = random.choice(fortunes)
                bot_message = Message(
                    content=f"🤖 おみくじBot：{result}",
                    user_id=1  # 最初に登録したユーザー(ID:1)がシステム役として返信
                )
                db.session.add(bot_message)
                db.session.commit()
                
            return redirect("/chat")

    # メッセージ一覧を古い順（昇順）に取得して表示
    messages = Message.query.order_by(Message.created_at.asc()).all()
    return render_template("chat.html", messages=messages)

# ----------------------------
# 7. チャットメッセージ編集機能（Botブロック対応）
# ----------------------------
@app.route("/edit/<int:message_id>", methods=["POST"])
@login_required
def edit_message(message_id):
    message = Message.query.get_or_404(message_id)

    # もしBotのメッセージ（🤖を含む）だったら編集を完全に拒否
    if "🤖" in message.content:
        return jsonify({"success": False, "error": "システムメッセージは編集できません"}), 403

    # 自分の投稿以外は編集不可（セキュリティチェック）
    if message.user_id != current_user.id:
        return jsonify({"success": False, "error": "編集権限がありません"}), 403

    # JavaScript（Fetch API）から送られてきた内容を取得
    content = request.form.get("content", "").strip()

    if content:
        message.content = content
        message.edited = True
        db.session.commit()
        return jsonify({"success": True, "content": content})

    return jsonify({"success": False, "error": "メッセージが空です"}), 400

# ----------------------------
# 8. チャット削除（LINE風・スクロールキープ対応）
# ----------------------------
@app.route("/delete/<int:message_id>")
@login_required
def delete_message(message_id):
    message = Message.query.get_or_404(message_id)

    # 自分の投稿以外は削除不可
    if message.user_id != current_user.id:
        return "削除権限がありません"

    # 完全にDBから削除するのではなく、内容を書き換えて「削除済み」状態にする
    message.content = f"{message.user.username}は、メッセージを削除しました。"
    # 画像が添付されていた場合は、削除のタイミングで見えなくする
    message.image_file = None
    
    db.session.commit()

    # URLに deleted=true を付与してリダイレクト（HTML側のJavaScriptで検知して位置固定するため）
    return redirect(url_for('chat', deleted='true'))

# データベースのテーブルを作成
with app.app_context():
    db.create_all()

# アプリケーションをデバッグモードで実行
if __name__ == "__main__":
    app.run(debug=True)