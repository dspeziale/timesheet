from datetime import date, timedelta

from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required
from app import db
from app.models.project import Project
from app.models.customer import Customer
from app.models.timesheet import TimesheetEntry
from app.forms.project_forms import ProjectForm
from app.utils.holidays import open_year

projects_bp = Blueprint('projects', __name__, url_prefix='/projects')


def _customer_choices(include_id=None):
    """Clienti attivi, piu' quello gia' associato alla commessa: un cliente
    disattivato non deve sparire dal menu di una commessa storica."""
    clienti = Customer.query.filter(
        db.or_(Customer.active.is_(True), Customer.id == include_id)
    ).order_by(Customer.company_name).all()
    return [(c.id, c.company_name) for c in clienti]


def _validate_project(form, exclude_id=None):
    """Controlli che il form da solo non fa: codice univoco e date coerenti.
    Restituisce True se si puo' salvare."""
    ok = True
    duplicato = Project.query.filter(Project.code == form.code.data)
    if exclude_id is not None:
        duplicato = duplicato.filter(Project.id != exclude_id)
    if duplicato.first():
        form.code.errors.append('Esiste gia\' una commessa con questo codice.')
        ok = False
    if form.end_date.data and form.end_date.data < form.start_date.data:
        form.end_date.errors.append('La data fine precede la data inizio.')
        ok = False
    return ok


@projects_bp.route('/')
@login_required
def index():
    projects = Project.query.order_by(Project.start_date.desc()).all()
    return render_template('projects/index.html', title='Progetti', projects=projects)


@projects_bp.route('/add', methods=['GET', 'POST'])
@login_required
def add():
    form = ProjectForm()
    form.customer_id.choices = _customer_choices()
    if form.validate_on_submit() and _validate_project(form):
        project = Project(
            code=form.code.data,
            name=form.name.data,
            customer_id=form.customer_id.data,
            start_date=form.start_date.data,
            end_date=form.end_date.data,
            daily_rate=form.daily_rate.data,
            status=form.status.data,
            notes=form.notes.data,
            trasferta_transport=form.trasferta_transport.data,
            trasferta_meal=form.trasferta_meal.data,
            trasferta_extra=form.trasferta_extra.data
        )
        db.session.add(project)
        db.session.commit()
        flash('Progetto aggiunto con successo!', 'success')
        return redirect(url_for('projects.index'))
    return render_template('projects/form.html', title='Nuovo Progetto', form=form)


@projects_bp.route('/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit(id):
    project = Project.query.get_or_404(id)
    form = ProjectForm(obj=project)
    form.customer_id.choices = _customer_choices(project.customer_id)
    if form.validate_on_submit() and _validate_project(form, exclude_id=project.id):
        vecchia_tariffa = float(project.daily_rate or 0)
        form.populate_obj(project)
        db.session.commit()
        flash('Progetto aggiornato con successo!', 'success')
        giornate = project.timesheets.count()
        if giornate and float(project.daily_rate or 0) != vecchia_tariffa:
            # La tariffa vale per tutte le giornate della commessa, anche
            # quelle gia' fatturate: per un nuovo accordo serve un rinnovo.
            flash('Hai cambiato la tariffa di una commessa con %d giornate gia\' '
                  'registrate: i riepiloghi dei mesi passati ora usano la nuova '
                  'tariffa. Se e\' cambiato il contratto, usa "Rinnova contratto" '
                  'per conservare lo storico.' % giornate, 'warning')
        return redirect(url_for('projects.index'))
    return render_template('projects/form.html', title='Modifica Progetto', form=form,
                           project=project)


@projects_bp.route('/renew/<int:id>', methods=['GET', 'POST'])
@login_required
def renew(id):
    """Nuovo contratto che sostituisce questa commessa da una certa data.

    Si crea una nuova commessa (con il suo codice, la sua tariffa e le sue
    spese) e la precedente viene chiusa il giorno prima: le giornate gia'
    registrate restano sul vecchio contratto, quelle nuove vanno sul nuovo.
    """
    old = Project.query.get_or_404(id)
    form = ProjectForm()
    form.customer_id.choices = _customer_choices(old.customer_id)

    if request.method == 'GET':
        # Proposta: stessi dati, a partire dal primo gennaio successivo
        # (o dal giorno dopo la fine gia' fissata del vecchio contratto).
        if old.end_date:
            start = old.end_date + timedelta(days=1)
        else:
            start = date(max(date.today().year, old.start_date.year) + 1, 1, 1)
        form.code.data = '%s-%d' % (old.code, start.year)
        form.name.data = old.name
        form.customer_id.data = old.customer_id
        form.start_date.data = start
        form.daily_rate.data = old.daily_rate
        form.status.data = 'Attivo'
        form.trasferta_transport.data = old.trasferta_transport
        form.trasferta_meal.data = old.trasferta_meal
        form.trasferta_extra.data = old.trasferta_extra

    if form.validate_on_submit() and _validate_project(form):
        start = form.start_date.data
        if start <= old.start_date:
            form.start_date.errors.append(
                'Il nuovo contratto deve iniziare dopo il %s, data di inizio '
                'di quello attuale.' % old.start_date.strftime('%d/%m/%Y'))
        else:
            # Giornate gia' registrate sul vecchio contratto dopo la data di
            # subentro: con la chiusura resterebbero fuori dal periodo e non
            # verrebbero piu' fatturate.
            orfane = old.timesheets.filter(TimesheetEntry.work_date >= start).count()

            new = Project(
                code=form.code.data,
                name=form.name.data,
                customer_id=form.customer_id.data,
                start_date=start,
                end_date=form.end_date.data,
                daily_rate=form.daily_rate.data,
                status=form.status.data,
                notes=form.notes.data,
                trasferta_transport=form.trasferta_transport.data,
                trasferta_meal=form.trasferta_meal.data,
                trasferta_extra=form.trasferta_extra.data,
                previous_project_id=old.id,
            )
            db.session.add(new)

            chiusura = start - timedelta(days=1)
            if old.end_date is None or old.end_date > chiusura:
                old.end_date = chiusura
            old.status = 'Chiuso'

            spostate = 0
            if orfane:
                # Le giornate dal subentro in poi appartengono al nuovo contratto
                db.session.flush()
                spostate = TimesheetEntry.query.filter(
                    TimesheetEntry.project_id == old.id,
                    TimesheetEntry.work_date >= start,
                ).update({'project_id': new.id}, synchronize_session=False)

            # Apertura dell'esercizio del nuovo contratto: festivita' nazionali
            # in tabella e registrate come ferie dal giorno di subentro.
            esercizio = open_year(start.year, from_date=start)

            db.session.commit()
            msg = ('Contratto rinnovato: %s chiuso al %s, %s in vigore dal %s.'
                   % (old.code, old.end_date.strftime('%d/%m/%Y'),
                      new.code, start.strftime('%d/%m/%Y')))
            if spostate:
                msg += (' %d giornate gia\' registrate dal %s sono state spostate '
                        'sul nuovo contratto.' % (spostate, start.strftime('%d/%m/%Y')))
            if esercizio['registrate']:
                msg += (' Esercizio %d aperto: %d festivita\' registrate come ferie.'
                        % (start.year, esercizio['registrate']))
            flash(msg, 'success')
            return redirect(url_for('projects.index'))

    return render_template('projects/form.html',
                           title='Rinnova contratto - %s' % old.code,
                           form=form, renew_from=old)


@projects_bp.route('/delete/<int:id>', methods=['POST'])
@login_required
def delete(id):
    project = Project.query.get_or_404(id)
    giornate = project.timesheets.count()
    if giornate:
        # Eliminarla cancellerebbe lo storico di fatturato: si chiude.
        project.status = 'Chiuso'
        db.session.commit()
        flash('La commessa ha %d giornate registrate, quindi e\' stata chiusa '
              'invece che eliminata per conservarne lo storico.' % giornate, 'warning')
        return redirect(url_for('projects.index'))
    for rinnovo in project.renewals:
        rinnovo.previous_project_id = None
    db.session.delete(project)
    db.session.commit()
    flash('Progetto eliminato.', 'success')
    return redirect(url_for('projects.index'))
