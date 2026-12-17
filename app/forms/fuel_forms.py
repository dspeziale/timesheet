from flask_wtf import FlaskForm
from wtforms import (DateField, IntegerField, DecimalField, BooleanField,
                     TextAreaField, SubmitField)
from wtforms.validators import DataRequired, Optional, NumberRange


class FuelRefillForm(FlaskForm):
    date = DateField('Data', format='%Y-%m-%d', validators=[DataRequired()])
    odometer_km = IntegerField('Km contachilometri',
                               validators=[DataRequired(), NumberRange(min=0, max=9999999)])
    amount = DecimalField('Importo pagato', places=2,
                          validators=[DataRequired(), NumberRange(min=0.01)])
    price_per_liter = DecimalField('Prezzo al litro', places=3,
                                   validators=[Optional(), NumberRange(min=0.001, max=99)])
    full_tank = BooleanField('Pieno', default=True)
    notes = TextAreaField('Note', validators=[Optional()])
    submit = SubmitField('Salva rifornimento')
