from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, BooleanField, SubmitField, SelectField
from wtforms.validators import DataRequired, EqualTo, Length

class LoginForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired()])
    password = PasswordField('Password', validators=[DataRequired()])
    remember_me = BooleanField('Ricordami')
    submit = SubmitField('Accedi')

class ProfileForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired()])
    submit = SubmitField('Salva Profilo')


class ChangePasswordForm(FlaskForm):
    current_password = PasswordField('Password attuale', validators=[DataRequired()])
    new_password = PasswordField('Nuova password', validators=[
        DataRequired(), Length(min=8, message='La nuova password deve avere almeno 8 caratteri.')])
    confirm_password = PasswordField('Ripeti la nuova password', validators=[
        DataRequired(), EqualTo('new_password', message='Le due password non coincidono.')])
    submit = SubmitField('Cambia password')


RUOLI = [('Admin', 'Amministratore'), ('Utente', 'Utente')]


class UserCreateForm(FlaskForm):
    username = StringField('Username o email', validators=[DataRequired(), Length(max=64)])
    password = PasswordField('Password provvisoria', validators=[
        DataRequired(), Length(min=8, message='La password deve avere almeno 8 caratteri.')])
    role = SelectField('Ruolo', choices=RUOLI, default='Admin')
    must_change_password = BooleanField('Cambio password obbligatorio al primo accesso', default=True)
    submit = SubmitField('Crea utente')


class UserResetPasswordForm(FlaskForm):
    password = PasswordField('Nuova password provvisoria', validators=[
        DataRequired(), Length(min=8, message='La password deve avere almeno 8 caratteri.')])
    submit = SubmitField('Reimposta')
