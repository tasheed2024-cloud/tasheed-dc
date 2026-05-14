from flask import Flask, render_template, request, redirect, url_for, flash, send_from_directory, abort, session
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from flask_socketio import SocketIO, emit
online_users = {}
from dotenv import load_dotenv
from datetime import datetime
import os
import shutil
import zipfile
from werkzeug.utils import secure_filename
from PIL import Image
import io
from translations import get_translation

load_dotenv()

app = Flask(__name__, template_folder=os.path.join(os.path.dirname(__file__), 'templates'), static_folder=os.path.join(os.path.dirname(__file__), 'static'))

app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'tasheed_secret_key_change_me')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///tasheed.db'


app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = 'uploads'

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
socketio = SocketIO(app, cors_allowed_origins='*')

# Ensure DB schema even when the app is started by an external runner.
# NOTE: Models are defined below, so here we only ensure schema.
with app.app_context():
    db.create_all()
    try:
        from sqlalchemy import text
        cols = db.session.execute(text("PRAGMA table_info(department)")).fetchall()
        col_names = [c[1] for c in cols]
        if 'parent_id' not in col_names:
            db.session.execute(
                text('ALTER TABLE department ADD COLUMN parent_id INTEGER REFERENCES department(id)')
            )
            db.session.commit()
    except Exception:
        pass

# Models


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(120), nullable=False)
    role = db.Column(db.String(20), default='user')

class File(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(200), nullable=False)
    dept_id = db.Column(db.Integer, db.ForeignKey('department.id'), nullable=False)
    subsection = db.Column(db.String(50), default='general')
    path = db.Column(db.String(300), nullable=False)
    status = db.Column(db.String(20), default='pending')
    uploaded_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    upload_date = db.Column(db.DateTime, default=datetime.utcnow)
    dept = db.relationship('Department', backref='files')
    user = db.relationship('User', backref='files')

class Department(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    parent_id = db.Column(db.Integer, db.ForeignKey('department.id'), nullable=True)
    children = db.relationship('Department', backref=db.backref('parent', remote_side=[id]), lazy='dynamic')

class UserDeptPermission(db.Model):
    __tablename__ = 'user_dept_permission'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    dept_id = db.Column(db.Integer, db.ForeignKey('department.id'), nullable=False)
    user = db.relationship('User', backref=db.backref('dept_permissions', cascade='all, delete-orphan'))
    dept = db.relationship('Department', backref=db.backref('user_permissions', cascade='all, delete-orphan'))
    __table_args__ = (
        db.UniqueConstraint('user_id', 'dept_id', name='uq_user_dept_permission'),
    )

@login_manager.user_loader

def load_user(user_id):
    return db.session.get(User, int(user_id))


def get_allowed_dept_ids(user):
    """Return list of dept_ids user can access.
    - admin can access all depts.
    - other roles depend on user_dept_permission.
    """
    if not user:
        return []
    if user.role == 'admin':
        return [d.id for d in Department.query.all()]
    perms = UserDeptPermission.query.filter_by(user_id=user.id).all()
    return [p.dept_id for p in perms]


def user_can_access_dept(user, dept_obj):
    if not user or not dept_obj:
        return False
    if user.role == 'admin':
        return True
    allowed = get_allowed_dept_ids(user)
    return dept_obj.id in allowed


def allowed_file(filename):
    return True


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        if User.query.filter_by(username=username).first():
            flash('اسم المستخدم موجود')
            return render_template('register.html')
        user = User(username=username, password_hash=generate_password_hash(password))
        db.session.add(user)
        db.session.commit()
        flash('تم التسجيل بنجاح')
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            return redirect(url_for('dashboard'))
        flash('بيانات خاطئة')
    return render_template('login_new.html')



@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route('/')
def index():
    return redirect(url_for('login'))

@app.route('/admin/users', methods=['GET', 'POST'])
@login_required
def admin_users():
    if current_user.role not in ['admin', 'users_manager']:
        flash('عذراً، لا تملك صلاحية إدارة المستخدمين.')
        return redirect(url_for('dashboard'))

    # Allow multiple roles to manage users
    if request.method == 'POST':
        action = request.form.get('action')

        # UPDATE DEPT PERMISSIONS
        if action == 'set_dept_permissions':
            user_id = int(request.form.get('user_id'))
            user_obj = User.query.get_or_404(user_id)
            # dept_ids can be empty => clear permissions
            dept_ids = request.form.getlist('dept_ids')

            # normalize ints, drop invalid
            dept_id_ints = []
            for d in dept_ids:
                try:
                    dept_id_ints.append(int(d))
                except Exception:
                    pass

            # If admin, grant all implicitly
            if user_obj.role == 'admin':
                # clear explicit permissions; admin bypasses anyway
                UserDeptPermission.query.filter_by(user_id=user_obj.id).delete()
                db.session.commit()
                flash('تم تحديث صلاحيات الأقسام للمستخدم (admin بدون قيود)')
                return redirect(url_for('admin_users'))

            # Clear and re-create permissions for simplicity
            UserDeptPermission.query.filter_by(user_id=user_obj.id).delete()
            for dept_id in set(dept_id_ints):
                # skip non-existing depts
                if Department.query.get(dept_id):
                    db.session.add(UserDeptPermission(user_id=user_obj.id, dept_id=dept_id))
            db.session.commit()
            flash('تم تحديث صلاحيات الأقسام بنجاح')
            return redirect(url_for('admin_users'))


        # CREATE
        if action == 'create':
            username = (request.form.get('username') or '').strip()
            password = request.form.get('password') or ''
            role = (request.form.get('role') or 'user').strip()

            if not username or not password:
                flash('اسم المستخدم أو كلمة المرور غير صالحة')
                return redirect(url_for('admin_users'))
            if User.query.filter_by(username=username).first():
                flash('اسم المستخدم موجود مسبقاً')
                return redirect(url_for('admin_users'))

            # Prevent non-admin from assigning admin role
            if current_user.role != 'admin' and role == 'admin':
                flash('غير مسموح لغير admin بتعيين دور admin')
                return redirect(url_for('admin_users'))

            user = User(username=username, password_hash=generate_password_hash(password), role=role)
            db.session.add(user)
            db.session.commit()
            flash('تم إنشاء المستخدم بنجاح')
            return redirect(url_for('admin_users'))

        # UPDATE ROLE
        if action == 'update_role':
            try:
                user_id = int(request.form.get('user_id'))
            except Exception:
                abort(400)

            new_role = (request.form.get('role') or 'user').strip()
            user_obj = User.query.get_or_404(user_id)

            # Prevent editing admin by non-admin
            if user_obj.username == 'admin' and current_user.role != 'admin':
                flash('غير مسموح لك بتعديل دور admin')
                return redirect(url_for('admin_users'))

            # Prevent users_manager from assigning admin role
            if current_user.role != 'admin' and new_role == 'admin':
                flash('غير مسموح لغير admin بتعيين دور admin')
                return redirect(url_for('admin_users'))

            user_obj.role = new_role
            db.session.commit()
            flash('تم تحديث الدور بنجاح')
            return redirect(url_for('admin_users'))

        # DELETE
        if action == 'delete':
            try:
                user_id = int(request.form.get('user_id'))
            except Exception:
                abort(400)

            user_obj = User.query.get_or_404(user_id)

            # Prevent deleting admin unless admin
            if user_obj.username == 'admin' and current_user.role != 'admin':
                flash('غير مسموح لك بحذف admin')
                return redirect(url_for('admin_users'))

            db.session.delete(user_obj)
            db.session.commit()
            flash('تم حذف المستخدم بنجاح')
            return redirect(url_for('admin_users'))

    roles = ['user', 'admin', 'users_manager']
    users = User.query.order_by(User.username.asc()).all()
    all_depts = Department.query.order_by(Department.name).all()
    user_allowed_depts = {
        u.id: set(get_allowed_dept_ids(u)) if u.role != 'admin' else set(d.id for d in all_depts)
        for u in users
    }

    return render_template(
        'admin_users.html',
        users=users,
        roles=roles,
        depts=all_depts,
        user_allowed_depts=user_allowed_depts,
    )



@app.route('/admin/depts', methods=['GET', 'POST'])
@login_required
def admin_depts():
    if current_user.role != 'admin':
        flash('عذراً، لا تملك صلاحية الوصول لإدارة الأقسام.')
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        name = request.form['name'].strip()
        parent_id = request.form.get('parent_id')
        # Check if dept with same name exists under same parent
        if parent_id:
            parent = Department.query.get(parent_id)
            existing = Department.query.filter_by(name=name, parent_id=parent_id).first()
        else:
            existing = Department.query.filter_by(name=name, parent_id=None).first()
        
        if name and not existing:
            new_dept = Department(name=name, parent_id=int(parent_id) if parent_id else None)
            db.session.add(new_dept)
            db.session.commit()
            flash(f'تم إضافة القسم: {name}')
        else:
            flash('القسم موجود أو فارغ')
    
    # Get main depts (no parent) and sub-depts
    main_depts = Department.query.filter_by(parent_id=None).order_by(Department.name).all()
    sub_depts = Department.query.filter(Department.parent_id!=None).order_by(Department.name).all()
    
    return render_template('admin_depts.html', main_depts=main_depts, sub_depts=sub_depts)

@app.route('/enshaei')
@login_required
def enshaei():
    dept_obj = Department.query.filter_by(name='الانشائي').first()
    if not dept_obj:
        flash('قسم الإنشائي غير موجود. أضفه من /admin/depts.')
        return redirect(url_for('admin_depts'))

    if not user_can_access_dept(current_user, dept_obj):
        files = []
    else:
        files = File.query.filter_by(dept_id=dept_obj.id).order_by(File.upload_date.desc()).all()

    return render_template('enshaei_main.html', files=files, dept=dept_obj.name, dept_id=dept_obj.id)


@app.route('/mekteb')
@login_required
def mekteb():
    dept_obj = Department.query.filter_by(name='المكتب الفني').first()
    if not dept_obj:
        flash('قسم المكتب الفني غير موجود. أضفه من /admin/depts.')
        return redirect(url_for('admin_depts'))

    if not user_can_access_dept(current_user, dept_obj):
        files = []
    else:
        files = File.query.filter_by(dept_id=dept_obj.id).order_by(File.upload_date.desc()).all()

    return render_template('mekteb_main.html', files=files, dept=dept_obj.name, dept_id=dept_obj.id)


@app.route('/mekteb/<project_name>')
@login_required
def mekteb_project(project_name):
    dept_obj = Department.query.filter_by(name='المكتب الفني').first()
    if not dept_obj:
        flash('قسم المكتب الفني غير موجود.')
        return redirect(url_for('admin_depts'))

    if not user_can_access_dept(current_user, dept_obj):
        return render_template('mekteb_project.html', files=[], dept=dept_obj, project_name=project_name, subsection=request.args.get('sub', 'general'))

    # Valid projects
    if project_name not in ['مروج', 'رايه', 'صواري']:
        flash('المشروع غير موجود.')
        return redirect(url_for('mekteb'))
    subsection = request.args.get('sub', 'general')
    if subsection and subsection != 'general':
        full_subsection = f"{project_name}-{subsection}"
        files = File.query.filter_by(dept_id=dept_obj.id, subsection=full_subsection).order_by(File.upload_date.desc()).all()
    else:
        # Show all files for this project across all subsections
        files = File.query.filter(
            File.dept_id == dept_obj.id,
            File.subsection.startswith(project_name + '-')
        ).order_by(File.upload_date.desc()).all()
    return render_template('mekteb_project.html', files=files, dept=dept_obj, project_name=project_name, subsection=subsection)

@app.route('/dept', methods=['GET', 'POST'])
@login_required
def dept_page():

    dept_name = request.args.get('dept') or request.form.get('dept')

    if not dept_name:

        flash('لم يتم تحديد القسم.')
        return redirect(url_for('dashboard'))
    dept_obj = Department.query.filter_by(name=dept_name).first()
    if not dept_obj:
        flash(f'القسم "{dept_name}" غير موجود.')
        return redirect(url_for('dashboard'))

    # Dept permission check
    if not user_can_access_dept(current_user, dept_obj):
        abort(403)

    subsection = request.args.get('sub', 'general')

    if request.args.get('sub'):

        files = File.query.filter_by(dept_id=dept_obj.id, subsection=subsection).order_by(File.upload_date.desc()).all()
    else:
        files = File.query.filter_by(dept_id=dept_obj.id).order_by(File.upload_date.desc()).all()

    return render_template('dept_main.html', files=files, dept=dept_obj, dept_id=dept_obj.id, subsection=subsection)


@app.route('/dc/<qetaa_id>')
@login_required
def dc_piece(qetaa_id):

    # qetaa_id: qetaa5 | qetaa6 | qetaa23
    if qetaa_id not in ['qetaa5', 'qetaa6', 'qetaa23']:
        abort(404)

    # Departments
    dept_names = {
        'electric': 'الكهرباء',
        'mechanical': 'الميكانيكا',
        'structural': 'الانشائي',
        'architecture': 'المعماري'
    }

    dept_objs = {}
    for key, name in dept_names.items():
        obj = Department.query.filter_by(name=name).first()
        if not obj:
            abort(404)
        dept_objs[key] = obj

    # Dept permission check per fixed DC departments
    if not user_can_access_dept(current_user, dept_objs['electric']):
        files_electric = []
    else:
        files_electric = File.query.filter_by(dept_id=dept_objs['electric'].id, subsection=qetaa_id).order_by(File.upload_date.desc()).all()

    if not user_can_access_dept(current_user, dept_objs['mechanical']):
        files_mechanical = []
    else:
        files_mechanical = File.query.filter_by(dept_id=dept_objs['mechanical'].id, subsection=qetaa_id).order_by(File.upload_date.desc()).all()

    if not user_can_access_dept(current_user, dept_objs['structural']):
        files_structural = []
    else:
        files_structural = File.query.filter_by(dept_id=dept_objs['structural'].id, subsection=qetaa_id).order_by(File.upload_date.desc()).all()

    if not user_can_access_dept(current_user, dept_objs['architecture']):
        files_architecture = []
    else:
        files_architecture = File.query.filter_by(dept_id=dept_objs['architecture'].id, subsection=qetaa_id).order_by(File.upload_date.desc()).all()


    return render_template(
        'dc_piece.html',
        piece_id=qetaa_id.replace('qetaa', ''),
        files_electric=files_electric,
        files_mechanical=files_mechanical,
        files_structural=files_structural,
        files_architecture=files_architecture,
        dept_electric=dept_objs['electric'].name,
        dept_mechanical=dept_objs['mechanical'].name,
        dept_structural=dept_objs['structural'].name,
        dept_architecture=dept_objs['architecture'].name,
    )


@app.route('/qetaa/<dept>/<qetaa_id>')
@login_required
def qetaa_dept(dept, qetaa_id):

    # qetaa_id: qetaa5 | qetaa6 | qetaa23

    if qetaa_id not in ['qetaa5', 'qetaa6', 'qetaa23']:
        abort(404)

    dept_obj = Department.query.filter_by(name=dept).first()
    if not dept_obj:
        abort(404)

    # Dept permission check
    if not user_can_access_dept(current_user, dept_obj):
        abort(403)


    files = File.query.filter_by(dept_id=dept_obj.id, subsection=qetaa_id).order_by(File.upload_date.desc()).all()
    approved_count = len([f for f in files if f.status == 'approved'])
    pending_count = len([f for f in files if f.status == 'pending'])
    rejected_count = len([f for f in files if f.status == 'rejected'])

    qetaa_number = qetaa_id.replace('qetaa', '')
    # Arabic display name
    qetaa_display_map = {
        'qetaa5': 'قطعة 5',
        'qetaa6': 'قطعة 6',
        'qetaa23': 'قطعة 23',
    }
    qetaa_display_name = qetaa_display_map.get(qetaa_id, qetaa_number)

    return render_template(
        'qetaa_generic.html',
        qetaa_files=files,
        approved_count=approved_count,
        pending_count=pending_count,
        rejected_count=rejected_count,
        dept_name=dept_obj.name,
        qetaa_id=qetaa_number,
        qetaa_subsection=qetaa_id,
        qetaa_display_name=qetaa_display_name,
    )





@app.route('/elaemadat')
@login_required
def elaemadat():
    dept_obj = Department.query.filter_by(name='الانشائي').first()
    if not dept_obj:
        abort(404)

    if not user_can_access_dept(current_user, dept_obj):
        files = []
    else:
        files = File.query.filter(File.status == 'approved', File.dept_id==dept_obj.id, subsection='dependencies').order_by(File.upload_date.desc()).all()

    approved_count = len(files)
    if not user_can_access_dept(current_user, dept_obj):
        pending_count = 0
        rejected_count = 0
    else:
        pending_count = File.query.filter(File.status == 'pending', File.dept_id==dept_obj.id, subsection='dependencies').count()
        rejected_count = File.query.filter(File.status == 'rejected', File.dept_id==dept_obj.id, subsection='dependencies').count()

    return render_template('elaemadat.html', elaemadat_files=files, approved_count=approved_count, pending_count=pending_count, rejected_count=rejected_count, dept=dept_obj.name)

@app.route('/admin/delete_dept/<int:dept_id>')
@login_required
def delete_dept(dept_id):
    if current_user.role != 'admin':
        abort(403)
    dept = Department.query.get_or_404(dept_id)
    db.session.delete(dept)
    db.session.commit()
    flash(f'تم حذف القسم: {dept.name}')
    return redirect(url_for('admin_depts'))

@app.route('/dashboard')
@login_required
def dashboard():
    dept_id = request.args.get('dept')
    allowed_dept_ids = set(get_allowed_dept_ids(current_user)) if current_user.role != 'admin' else None

    if dept_id:
        # Validate dept_id is allowed for non-admin
        if current_user.role != 'admin' and int(dept_id) not in allowed_dept_ids:
            abort(403)
        files = File.query.filter(File.dept_id == dept_id, File.uploaded_by == current_user.id).order_by(File.upload_date.desc()).all()

    else:
        files = File.query.filter_by(uploaded_by=current_user.id).order_by(File.upload_date.desc()).all()

    can_manage_users = current_user.role in ['admin', 'users_manager']
    users = []
    roles = ['user', 'admin', 'users_manager']
    if can_manage_users:
        users = User.query.order_by(User.username.asc()).all()

    return render_template(
        'dashboard.html',
        files=files,
        depts=Department.query.order_by(Department.name).all(),
        can_manage_users=can_manage_users,
        users=users,
        roles=roles,
    )


@app.route('/upload', methods=['GET', 'POST'])
@login_required
def upload_page():
    subsection = request.args.get('subsection', 'general')
    dept_name = request.args.get('dept', '')
    if request.method == 'POST':
        dept = request.form['dept']
        subsection = request.form.get('subsection', 'general')
        files = request.files.getlist('file')
        if not files or all(f.filename == '' for f in files):
            flash('لا يوجد ملفات محددة')
            return redirect(url_for('upload_page'))
        dept_obj = Department.query.filter_by(name=dept).first()
        if not dept_obj:
            flash('القسم غير موجود')
            return redirect(url_for('upload_page'))

        # Authorization: users can only upload to depts they are allowed to access.
        # admin can upload to all depts.
        if not user_can_access_dept(current_user, dept_obj):
            abort(403)
        success_count = 0
        for file in files:
            if file and file.filename != '':
                filename = secure_filename(file.filename)
                filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                os.makedirs(os.path.dirname(filepath), exist_ok=True)
                file.save(filepath)
                new_file = File(filename=filename, dept_id=dept_obj.id, subsection=subsection, path=filepath, uploaded_by=current_user.id)
                db.session.add(new_file)
                success_count += 1
                socketio.emit('new_file', {'filename': filename, 'dept': dept, 'subsection': subsection, 'user': current_user.username})
        db.session.commit()
        flash(f'تم رفع {success_count} ملف بنجاح في {subsection}!')
        return redirect(url_for('dept_page', dept=dept, sub=subsection))
    return render_template('upload.html', depts=Department.query.all(), subsection=subsection, dept_name=dept_name)

@app.route('/files/<filename>')
@login_required
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)


def can_delete_file(user, file_obj):
    """Policy: admin + users_manager can delete any file."""
    if not user or not file_obj:
        return False
    return user.role in ['admin', 'users_manager']


@app.route('/files/<int:file_id>/delete', methods=['POST'])
@login_required
def delete_file(file_id):
    file_obj = File.query.get_or_404(file_id)

    if not can_delete_file(current_user, file_obj):
        abort(403)

    # Try delete from filesystem (best effort)
    try:
        if file_obj.path and os.path.isfile(file_obj.path):
            os.remove(file_obj.path)
        else:
            # Fallback by filename under uploads folder
            candidate = os.path.join(app.config['UPLOAD_FOLDER'], file_obj.filename)
            if os.path.isfile(candidate):
                os.remove(candidate)
    except Exception:
        # keep DB consistent even if filesystem delete fails
        pass

    db.session.delete(file_obj)
    db.session.commit()
    socketio.emit('status_update', {'id': file_id, 'status': 'deleted'})
    flash('تم حذف الملف بنجاح')

    # Redirect back to dashboard filtered by dept (if possible)
    return redirect(url_for('dashboard', dept=file_obj.dept_id))


@app.route('/backup')
@login_required
def backup():
    backup_dir = r'E:\Tasheed 2027\backups'
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    zip_path = os.path.join(backup_dir, f'tasheed_backup_{timestamp}.zip')
    os.makedirs(backup_dir, exist_ok=True)
    with zipfile.ZipFile(zip_path, 'w') as zipf:
        zipf.write('tasheed.db')
        for root, dirs, files in os.walk(app.config['UPLOAD_FOLDER']):
            for file in files:
                zipf.write(os.path.join(root, file), os.path.relpath(os.path.join(root, file), '.'))
    flash(f'تم النسخ الاحتياطي: {zip_path}')
    return redirect(url_for('dashboard'))

@app.route('/status/<int:file_id>/<status>')
@login_required
def update_status(file_id, status):
    file_obj = File.query.get_or_404(file_id)

    # Authorization: only users allowed to approve/reject files in this file's dept.
    # Also allow uploader to update their own file (keeps existing behavior).
    dept_obj = file_obj.dept
    can_approve = False
    if current_user.role == 'admin':
        can_approve = True
    else:
        # uploader can update their own files
        if file_obj.uploaded_by == current_user.id:
            can_approve = True
        else:
            # others must have permission on the file's dept
            can_approve = user_can_access_dept(current_user, dept_obj)

    if can_approve:
        file_obj.status = status
        db.session.commit()
        socketio.emit('status_update', {'id': file_id, 'status': status})
        flash(f'تم تغيير الحالة إلى {status}')
    else:
        abort(403)

    return redirect(url_for('dashboard', dept=dept_obj.id))


@socketio.on('connect')
def handle_connect():
    emit('status', {'msg': 'تم الاتصال بالسيرفر'})

@socketio.on('join_chat')
def join_chat(data):
    username = data['username']
    online_users[request.sid] = username
    emit('user_joined', {'username': username}, broadcast=True)
    emit('online_users_update', {'users': list(online_users.values())}, broadcast=True)

@socketio.on('leave_chat')
def leave_chat():
    username = online_users.pop(request.sid, None)
    if username:
        emit('user_left', {'username': username}, broadcast=True)
        emit('online_users_update', {'users': list(online_users.values())}, broadcast=True)

@socketio.on('disconnect')
def handle_disconnect():
    leave_chat()

@socketio.on('typing')
def typing(data):
    emit('user_typing', {'username': data['username'], 'typing': data['typing']}, broadcast=True)

@socketio.on('chat_message')
def chat_message(data):
    emit('chat_message', data, broadcast=True)

@app.route('/set_language/<lang>')
def set_language(lang):
    if lang in ['ar', 'en']:
        session['lang'] = lang
    return redirect(request.referrer or url_for('index'))

@app.route('/api/online_users')
def api_online_users():
    return {'users': list(online_users.values())}

@app.context_processor
def inject_translations():
    lang = session.get('lang', 'ar')
    return dict(_=lambda key: get_translation(lang).get(key, key), lang=lang)

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        # Create parent_id column if it doesn't exist (for database migration)
        # Fix repeated runs on SQLite: "duplicate column name: parent_id"
        try:
            from sqlalchemy import text
            cols = db.session.execute(text("PRAGMA table_info(department)")).fetchall()
            col_names = [c[1] for c in cols]  # c[1] == name
            if 'parent_id' not in col_names:
                db.session.execute(
                    text('ALTER TABLE department ADD COLUMN parent_id INTEGER REFERENCES department(id)')
                )
                db.session.commit()
                print('Migration: Added parent_id column')
            else:
                print('Migration: parent_id column already exists')
        except Exception as e:
            print(f'Migration check: {e}')
        # Ensure all initial departments exist
        initial_depts = ['المكتب الفني', 'المخازن']


        for name in initial_depts:
            if not Department.query.filter_by(name=name).first():
                db.session.add(Department(name=name))
                print(f'Added department: {name}')
        db.session.commit()
        # Create default admin user if not exists
        if not User.query.filter_by(username='admin').first():
            admin_user = User(
                username='admin',
                password_hash=generate_password_hash('admin'),
                role='admin'
            )
            db.session.add(admin_user)
            db.session.commit()
            print('Default admin user created: username=admin, password=admin')
    socketio.run(app, host='0.0.0.0', port=5000, debug=True)
