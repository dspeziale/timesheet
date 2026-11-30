from app import db
from datetime import datetime

class Project(db.Model):
    __tablename__ = 'projects'
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(32), unique=True, nullable=False)
    name = db.Column(db.String(128), nullable=False)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date)
    daily_rate = db.Column(db.Numeric(10, 2), nullable=False)
    status = db.Column(db.String(32), default='Attivo') # Attivo, Chiuso
    notes = db.Column(db.Text)

    # Spese giornaliere rimborsate per ogni giorno di trasferta
    trasferta_transport = db.Column(db.Numeric(10, 2), nullable=False, default=0, server_default='0')
    trasferta_meal = db.Column(db.Numeric(10, 2), nullable=False, default=0, server_default='0')
    trasferta_extra = db.Column(db.Numeric(10, 2), nullable=False, default=0, server_default='0')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Contratto che questa commessa rinnova. Ogni contratto resta una commessa
    # a se', con le sue date e la sua tariffa: le giornate gia' registrate
    # restano agganciate al contratto in vigore quando sono state lavorate,
    # cosi' lo storico non cambia quando si passa al contratto nuovo.
    previous_project_id = db.Column(
        db.Integer, db.ForeignKey('projects.id', ondelete='SET NULL'), nullable=True)
    previous_project = db.relationship(
        'Project', remote_side=[id],
        backref=db.backref('renewals', lazy='dynamic'))

    timesheets = db.relationship('TimesheetEntry', backref='project', lazy='dynamic')

    def is_valid_on(self, day):
        """True se il contratto e' in vigore nel giorno indicato."""
        if self.start_date and day < self.start_date:
            return False
        if self.end_date and day > self.end_date:
            return False
        return True

    def overlaps(self, start, end):
        """True se il contratto e' in vigore per almeno un giorno del periodo."""
        if self.start_date and end < self.start_date:
            return False
        if self.end_date and start > self.end_date:
            return False
        return True

    @property
    def period_label(self):
        inizio = self.start_date.strftime('%d/%m/%Y') if self.start_date else '?'
        fine = self.end_date.strftime('%d/%m/%Y') if self.end_date else 'in corso'
        return '%s - %s' % (inizio, fine)

    @property
    def choice_label(self):
        """Etichetta per i menu: distingue i contratti successivi dello
        stesso progetto, che spesso hanno lo stesso nome."""
        return '%s - %s (%s)' % (self.code, self.name, self.period_label)

    @property
    def trasferta_daily_total(self):
        """Rimborso spese complessivo per una giornata di trasferta."""
        return (float(self.trasferta_transport or 0)
                + float(self.trasferta_meal or 0)
                + float(self.trasferta_extra or 0))

    def __repr__(self):
        return f'<Project {self.code} - {self.name}>'
