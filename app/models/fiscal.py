from app import db


class FiscalPeriod(db.Model):
    """Anno fiscale in cui si dichiara il fatturato di un mese di lavoro.

    Nel forfettario vale il principio di cassa: il lavoro di dicembre fatturato
    e incassato a gennaio si dichiara l'anno dopo. Senza una riga qui, il mese
    si dichiara nel suo stesso anno.
    """
    __tablename__ = 'fiscal_periods'
    id = db.Column(db.Integer, primary_key=True)
    year = db.Column(db.Integer, nullable=False)
    month = db.Column(db.Integer, nullable=False)
    fiscal_year = db.Column(db.Integer, nullable=False)

    __table_args__ = (db.UniqueConstraint('year', 'month', name='uq_fiscal_periods_year_month'),)

    @classmethod
    def fiscal_year_of(cls, year, month):
        riga = cls.query.filter_by(year=year, month=month).first()
        return riga.fiscal_year if riga else year

    @classmethod
    def set(cls, year, month, fiscal_year):
        """Imposta l'anno fiscale del mese; lo stesso anno toglie l'eccezione."""
        riga = cls.query.filter_by(year=year, month=month).first()
        if fiscal_year == year:
            if riga:
                db.session.delete(riga)
            return
        if riga is None:
            riga = cls(year=year, month=month)
            db.session.add(riga)
        riga.fiscal_year = fiscal_year

    def __repr__(self):
        return f'<FiscalPeriod {self.month:02d}/{self.year} -> {self.fiscal_year}>'
