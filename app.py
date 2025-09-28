
from datetime import datetime
from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, abort
)
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import or_
from werkzeug.security import generate_password_hash, check_password_hash
import os

app = Flask(__name__)

# ── 기본 설정 ──────────────────────────────────────────────
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-key")
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///bamboo.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db = SQLAlchemy(app)

# ── 모델 ──────────────────────────────────────────────────
class Post(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nickname = db.Column(db.String(40), nullable=False, default="익명")
    title = db.Column(db.String(120), nullable=False)
    content = db.Column(db.Text, nullable=False)
    password_hash = db.Column(db.String(255), nullable=True)  # 글 비번
    is_pinned = db.Column(db.Boolean, default=False)          # 상단 고정
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    comments = db.relationship("Comment", backref="post", cascade="all,delete", lazy=True)

    def set_password(self, raw):
        if raw:
            self.password_hash = generate_password_hash(raw)

    def verify(self, raw) -> bool:
        if not self.password_hash:
            # 비번이 없는 글은 수정/삭제 불가하게 처리
            return False
        return check_password_hash(self.password_hash, raw)

class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey("post.id"), nullable=False, index=True)
    nickname = db.Column(db.String(40), nullable=False, default="익명")
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

with app.app_context():
    db.create_all()

# ── 페이징 계산 ───────────────────────────────────────
def paginate(query, page, per_page=10):
    total = query.count()
    items = query.offset((page - 1) * per_page).limit(per_page).all()
    pages = (total + per_page - 1) // per_page
    return items, total, pages

# ── 라우트 ─────────────────────────────────────────────────
@app.route("/")
def home():
    return redirect(url_for("post_list"))

# 목록 + 검색 + 페이징
@app.route("/posts")
def post_list():
    q = request.args.get("q", "").strip()
    page = max(int(request.args.get("page", 1) or 1), 1)

    base = Post.query
    if q:
        like = f"%{q}%"
        base = base.filter(or_(Post.title.like(like), Post.content.like(like), Post.nickname.like(like)))

    base = base.order_by(Post.is_pinned.desc(), Post.id.desc())
    posts, total, pages = paginate(base, page, per_page=10)
    return render_template("posts_list.html", posts=posts, q=q, page=page, pages=pages, total=total)

# 글 보기
@app.route("/posts/<int:post_id>")
def post_detail(post_id):
    post = Post.query.get_or_404(post_id)
    comments = Comment.query.filter_by(post_id=post.id).order_by(Comment.id.asc()).all()
    return render_template("post_detail.html", post=post, comments=comments)

# 새 글
@app.route("/posts/new", methods=["GET", "POST"])
def post_new():
    if request.method == "POST":
        nickname = request.form.get("nickname") or "익명"
        title = (request.form.get("title") or "").strip()
        content = (request.form.get("content") or "").strip()
        password = request.form.get("password")  # 선택

        if not title or not content:
            flash("제목과 내용을 입력해 주세요")
            return redirect(url_for("post_new"))

        post = Post(nickname=nickname, title=title, content=content)
        post.set_password(password)
        db.session.add(post)
        db.session.commit()
        flash("등록되었습니다")
        return redirect(url_for("post_detail", post_id=post.id))

    return render_template("post_form.html", mode="new")

# 수정
@app.route("/posts/<int:post_id>/edit", methods=["GET", "POST"])
def post_edit(post_id):
    post = Post.query.get_or_404(post_id)

    if request.method == "POST":
        password = request.form.get("password")
        if not post.verify(password):
            flash("비밀번호가 맞지 않습니다")
            return redirect(url_for("post_edit", post_id=post.id))

        post.nickname = request.form.get("nickname") or "익명"
        title = (request.form.get("title") or "").strip()
        content = (request.form.get("content") or "").strip()
        if not title or not content:
            flash("제목과 내용을 입력해 주세요")
            return redirect(url_for("post_edit", post_id=post.id))

        post.title = title
        post.content = content
        db.session.commit()
        flash("수정되었습니다")
        return redirect(url_for("post_detail", post_id=post.id))

    return render_template("post_form.html", mode="edit", post=post)

# 삭제 확인 + 수행
@app.route("/posts/<int:post_id>/delete", methods=["GET", "POST"])
def post_delete(post_id):
    post = Post.query.get_or_404(post_id)
    if request.method == "POST":
        password = request.form.get("password")
        if not post.verify(password):
            flash("비밀번호가 맞지 않습니다")
            return redirect(url_for("post_delete", post_id=post.id))
        db.session.delete(post)
        db.session.commit()
        flash("삭제되었습니다")
        return redirect(url_for("post_list"))
    return render_template("password_form.html", post=post, action="delete")

# 댓글 작성
@app.route("/posts/<int:post_id>/comments", methods=["POST"])
def comment_add(post_id):
    post = Post.query.get_or_404(post_id)
    nickname = request.form.get("nickname") or "익명"
    content = (request.form.get("content") or "").strip()
    if not content:
        flash("댓글 내용을 입력해 주세요")
        return redirect(url_for("post_detail", post_id=post.id))
    cmt = Comment(post_id=post.id, nickname=nickname, content=content)
    db.session.add(cmt)
    db.session.commit()
    return redirect(url_for("post_detail", post_id=post.id))

# 운영용 상단 토글
@app.route("/posts/<int:post_id>/pin", methods=["POST"])
def post_pin(post_id):
    post = Post.query.get_or_404(post_id)
    post.is_pinned = not post.is_pinned
    db.session.commit()
    return redirect(url_for("post_list"))

if __name__ == "__main__":
    # 디버그 실행용
    app.run(debug=True)
