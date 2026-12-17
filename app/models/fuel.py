from app import db
from datetime import datetime


class FuelRefill(db.Model):
    """Rifornimento di carburante.

    I km sono la lettura del contachilometri al momento del rifornimento: la
    differenza con il rifornimento precedente da' i km percorsi. Il prezzo al
    litro e' facoltativo; se c'e', si ricavano i litri e quindi il consumo.
    """
    __tablename__ = 'fuel_refills'
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False, index=True)
    odometer_km = db.Column(db.Integer, nullable=False)
    amount = db.Column(db.Numeric(10, 2), nullable=False)          # importo pagato
    price_per_liter = db.Column(db.Numeric(6, 3), nullable=True)   # euro al litro
    # Pieno: il consumo si calcola tra un pieno e il successivo
    full_tank = db.Column(db.Boolean, nullable=False, default=True, server_default='1')
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def liters(self):
        """Litri riforniti, ricavati da importo e prezzo al litro."""
        if self.price_per_liter and float(self.price_per_liter) > 0:
            return float(self.amount) / float(self.price_per_liter)
        return None

    def __repr__(self):
        return f'<FuelRefill {self.date} {self.odometer_km} km {self.amount} EUR>'
