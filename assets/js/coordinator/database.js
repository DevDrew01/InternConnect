// Hydrate existing coordinator screens from records owned by the authenticated account.
window.syncCoordinatorState = async function(){
    const result = await window.ICCoordinatorApi.state();
    window.ICSchool?.useHours(result.requiredHours);   // the program's required hours (PLAN.md Phase 11)
    const partnerResult = await window.ICCoordinatorApi.partners();
    const applicationResult = await window.ICCoordinatorApi.applications();
    const placementResult = await window.ICCoordinatorApi.placements();
    cacheDatabasePlacements(placementResult.placements, placementResult.pipeline);
    cacheDatabaseAttendance((await window.ICCoordinatorApi.attendance()).attendance);
    cacheDatabaseTasks((await window.ICCoordinatorApi.tasks()).tasks);
    cacheDatabaseReports((await window.ICCoordinatorApi.reports()).reports);
    cacheDatabaseApplications(applicationResult.applications);
    // MOA dates matter to the directory only, so a failure here must not sign the coordinator out.
    if(typeof cacheDatabaseAgreements === 'function'){
        try { cacheDatabaseAgreements((await window.ICCoordinatorApi.agreements()).companies); }
        catch(error){ if(error.status === 401 || error.status === 403) throw error; showToast('MOA dates could not be loaded.', 'warn'); }
    }
    if(typeof cacheDatabaseCompanies === 'function'){
        try { cacheDatabaseCompanies((await window.ICCoordinatorApi.companies()).companies); }
        catch(error){ if(error.status === 401 || error.status === 403) throw error; showToast('Partners without an account could not be loaded.', 'warn'); }
    }
    const oldSession = getJSON('ic_session', {}) || {};
    const classes = getJSON('ic_classes', {});
    Object.keys(classes).forEach(code => {
        if(classes[code].databaseBatch && classes[code].coordinator === result.user.email) delete classes[code];
    });
    result.batches.forEach(batch => { classes[batch.code] = {...batch, databaseBatch: true}; });
    localStorage.setItem('ic_classes', JSON.stringify(classes));
    // Holidays and no-work days per batch: they decide which scheduled days count as absences
    if(typeof cacheDatabaseHolidays === 'function')
        await Promise.all(result.batches.map(async batch => cacheDatabaseHolidays(batch.code, (await window.ICCoordinatorApi.holidays(batch.code)).holidays)));
    const codes = new Set(result.batches.map(batch => batch.code));
    const users = getUsers();
    const students = result.students.map(student => {
        const old = users.find(u => u.role === 'student' && u.email.toLowerCase() === student.email.toLowerCase()) || {};
        const record = {...old, ...student};
        if(student.status === 'active') record.status = student.alumniRequest ? 'alumni_pending' : (old.status === 'intern' ? 'intern' : 'active');   // the server decides alumni status (PLAN.md 7C)
        delete record.password;
        return record;
    });
    const incoming = new Set(students.map(student => student.email.toLowerCase()));
    const partners = partnerResult.partners;
    const partnerEmails = new Set(partners.map(partner => partner.email.toLowerCase()));
    saveUsers(users.filter(u => !(u.role === 'student' && ((u.databaseAccount && codes.has(u.classCode)) || incoming.has(u.email.toLowerCase()))))
        .filter(u => !(u.role === 'partnercompany' && ((u.databaseAccount && codes.has(u.classCode)) || partnerEmails.has(u.email.toLowerCase()))))
        .concat(students, partners));
    localStorage.setItem('ic_session', JSON.stringify({...oldSession, ...result.user}));
    if(!codes.has(localStorage.getItem('ic_active_class')) && result.batches.length) setActiveClass(result.batches[0].code);
    refreshHeaderCode();
    await window.ICNotifications.load();
    return result;
};
