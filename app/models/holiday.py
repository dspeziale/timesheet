from app import db
from datetime import datetime

# Tipi di festivita': le nazionali sono generate automaticamente per ogni anno,
# le locali (es. il santo patrono) si aggiungono a mano.
TIPI_FESTIVITA = ('Nazionale', 'Locale')


class Holiday(db.Model):
    """Giorno festivo: se cade da lunedi' a venerdi' viene registrato come
    ferie all'apertura dell'esercizio, cosi' non entra nei giorni fatturati."""
    __tablename__ = 'holidays'
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False, unique=True, index=True)
    name = db.Column(db.String(128), nullable=False)
    kind = db.Column(db.String(16), nullable=False, default='Nazionale',
                     server_default='Nazionale')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def is_weekday(self):
        return self.date.weekday() < 5

    def __repr__(self):
        return f'<Holiday {self.date} {self.name}>'
