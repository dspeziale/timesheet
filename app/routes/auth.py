from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import current_user, login_user, logout_user, login_required
from urllib.parse import urlsplit
from app import db
from app.models.user import User
from functools import wraps

from app.forms.auth_forms import (LoginForm, ProfileForm, ChangePasswordForm,
                                  UserCreateForm, UserResetPasswordForm)

auth_bp = Blueprint('auth', __name__)

# Pagine raggiungibili anche con il cambio password in sospeso
_LIBERE_CON_CAMBIO = {'auth.change_password', 'auth.logout', 'static'}


@auth_bp.before_app_request
def _obbliga_cambio_password():
    """Con una password provvisoria si puo' solo cambiarla (o uscire)."""
    if (current_user.is_authenticated and current_user.must_change_password
            and request.endpoint not in _LIBERE_CON_CAMBIO):
        return redirect(url_for('auth.change_password'))


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if not current_user.is_admin:
            flash('Pagina riservata agli amministratori.', 'danger')
            return redirect(url_for('dashboard.index'))
        return view(*args, **kwargs)
    return wrapper

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard.index'))
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(username=form.username.data).first()
        if user is None or not user.check_password(form.password.data):
            flash('Username o password non validi', 'danger')
            return redirect(url_for('auth.login'))
        login_user(user, remember=form.remember_me.data)
        next_page = request.args.get('next')
        if not next_page or urlsplit(next_page).netloc != '':
            next_page = url_for('dashboard.index')
        return redirect(next_page)
    return render_template('auth/login.html', title='Sign In', form=form)

@auth_bp.route('/logout')
def logout():
    logout_user()
    return redirect(url_for('auth.login'))

@auth_bp.route('/init-admin')
def init_admin():
    user = User.query.filter_by(username='admin').first()
    if user is None:
        user = User(username='admin', role='admin')
        user.set_password('admin123')
        db.session.add(user)
        db.session.commit()
        return "Utente admin creato con successo! Username: admin | Password: admin123"
    return "L'utente admin esiste già."

@auth_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    form = ProfileForm()
    if form.validate_on_submit():
        nuovo = form.username.data.strip()
        altro = User.query.filter(User.username == nuovo, User.id != current_user.id).first()
        if altro:
            flash('Username già in uso.', 'danger')
            return render_template('auth/profile.html', title='Profilo Utente', form=form)
        current_user.username = nuovo
        db.session.commit()
        flash('Profilo aggiornato con successo.', 'success')
        return redirect(url_for('auth.profile'))
    elif request.method == 'GET':
        form.username.data = current_user.username
    return render_template('auth/profile.html', title='Profilo Utente', form=form)


@auth_bp.route('/profile/password', methods=['GET', 'POST'])
@login_required
def change_password():
    """Cambio password: chiede quella attuale e la nuova due volte."""
    form = ChangePasswordForm()
    if form.validate_on_submit():
        if not current_user.check_password(form.current_password.data):
            form.current_password.errors.append('La password attuale non è corretta.')
        elif form.new_password.data == form.current_password.data:
            form.new_password.errors.append('La nuova password deve essere diversa da quella attuale.')
        else:
            current_user.set_password(form.new_password.data)
            current_user.must_change_password = False
            db.session.commit()
            flash('Password modificata con successo.', 'success')
            return redirect(url_for('dashboard.index'))
    return render_template('auth/change_password.html', title='Cambia password', form=form,
                           obbligatorio=current_user.must_change_password)


# ---------------------------------------------------------------- Utenti

@auth_bp.route('/admin/users', methods=['GET', 'POST'])
@admin_required
def users():
    form = UserCreateForm()
    if form.validate_on_submit():
        username = form.username.data.strip()
        if User.query.filter(db.func.lower(User.username) == username.lower()).first():
            form.username.errors.append('Esiste già un utente con questo nome.')
        else:
            u = User(username=username, role=form.role.data,
                     must_change_password=form.must_change_password.data)
            u.set_password(form.password.data)
            db.session.add(u)
            db.session.commit()
            flash('Utente %s creato.' % username, 'success')
            return redirect(url_for('auth.users'))
    return render_template('auth/users.html', title='Utenti', form=form,
                           reset_form=UserResetPasswordForm(),
                           utenti=User.query.order_by(User.username).all())


@auth_bp.route('/admin/users/<int:user_id>/password', methods=['POST'])
@admin_required
def user_reset_password(user_id):
    u = db.get_or_404(User, user_id)
    form = UserResetPasswordForm()
    if form.validate_on_submit():
        u.set_password(form.password.data)
        u.must_change_password = u.id != current_user.id
        db.session.commit()
        flash('Password di %s reimpostata%s.' % (
            u.username, '' if u.id == current_user.id else ': dovrà cambiarla al prossimo accesso'),
            'success')
    else:
        for err in form.password.errors:
            flash(err, 'danger')
    return redirect(url_for('auth.users'))


@auth_bp.route('/admin/users/<int:user_id>/delete', methods=['POST'])
@admin_required
def user_delete(user_id):
    u = db.get_or_404(User, user_id)
    if u.id == current_user.id:
        flash('Non puoi eliminare il tuo utente.', 'danger')
    elif u.is_admin and sum(1 for x in User.query.all() if x.is_admin) <= 1:
        flash("Non puoi eliminare l'ultimo amministratore.", 'danger')
    else:
        nome = u.username
        db.session.delete(u)
        db.session.commit()
        flash('Utente %s eliminato.' % nome, 'success')
    return redirect(url_for('auth.users'))
