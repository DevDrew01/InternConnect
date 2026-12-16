(function(root){
  'use strict';
  const base = String(root.IC_APP_API_BASE || (location.protocol === 'https:' ? '/app-api' : 'http://' + (location.hostname || '127.0.0.1') + ':8001')).replace(/\/$/, '');
  async function request(path, options = {}){
    // studentAuth / coordinatorAuth are no longer needed: each role's session is its own HttpOnly cookie, sent with every call.
    const {studentAuth, coordinatorAuth, ...fetchOptions} = options;
    const controller = new AbortController(), timer = setTimeout(() => controller.abort(), 7000);
    try{
      const response = await fetch(base + path, {...fetchOptions, signal: controller.signal, credentials: 'include',
        headers: {'Content-Type': 'application/json', ...options.headers}});
      const body = await response.json();
      if(!response.ok){
        const detail = Array.isArray(body.detail) ? body.detail.map(item => item.msg).join(' ') : body.detail;
        const error = new Error(typeof detail === 'string' ? detail : detail?.message || 'Check the fields and try again.');
        error.retryAfter = Number(body.detail?.retry_after || response.headers.get('Retry-After') || 0);
        error.remainingAttempts = body.detail?.remaining_attempts;
        error.status = response.status; throw error;
      }
      return body;
    }finally{ clearTimeout(timer); }
  }
  // One stored attendance photo (QA M7), fetched with the session cookie and shown as a blob: address.
  root.ICAttendancePhoto = async link => {
    if(!/^\/api\/(student|coordinator)\/attendance\/photo\?/.test(String(link))) throw new Error('Not a photo link.');
    const response = await fetch(base + link, {credentials: 'include'});
    if(!response.ok) throw Object.assign(new Error('The photo could not be loaded.'), {status: response.status});
    return URL.createObjectURL(await response.blob());
  };
  root.ICAuthApi = {
    login: (email, password) => request('/api/auth/login', {method:'POST', body:JSON.stringify({email, password})}),
    // Sign-up page 1: is this class code open? Returns only program, school, theme and coordinator name.
    classCode: (code, role) => request('/api/auth/class-code/' + encodeURIComponent(code) + '?role=' + encodeURIComponent(role || 'student')),
    // Emailed sign-up codes (app-service/email_codes.py, D12).
    emailCodeMode: () => request('/api/auth/email-code/mode'),
    sendEmailCode: email => request('/api/auth/email-code', {method:'POST', body:JSON.stringify({email})}),
    verifyEmailCode: (email, code) => request('/api/auth/email-code/verify', {method:'POST', body:JSON.stringify({email, code})})
  };
  root.ICPostingApi = {
    me: () => request('/api/partner/me'),
    checkResumeCode: code => request('/api/partner/resume-codes/check', {method:'POST', body:JSON.stringify({code})}),
    savePhoto: avatar => request('/api/partner/profile/photo', {method: 'PUT', body: JSON.stringify({avatar})}),
    attendance: () => request('/api/partner/attendance'),
    agreements: () => request('/api/partner/agreements'),
    placements: () => request('/api/partner/placements'),
    applications: () => request('/api/partner/applications'),
    decideApplication: (id, status) => request('/api/partner/applications/' + encodeURIComponent(id), {method:'PUT', body:JSON.stringify({status})}),
    register: data => request('/api/auth/partner/register', {method: 'POST', body: JSON.stringify(data)}),
    login: (email, password) => request('/api/auth/partner/login', {method: 'POST', body: JSON.stringify({email, password})}),
    list: async (batch) => (await request('/api/postings?class_code=' + encodeURIComponent(batch))).postings,
    mine: async () => (await request('/api/partner/postings')).postings,
    save: async (posting, id) => (await request('/api/partner/postings' + (id ? '/' + encodeURIComponent(id) : ''), {method: id ? 'PUT' : 'POST', body: JSON.stringify(posting)})).id,
    logout: async () => { try { await request('/api/auth/partner/session', {method: 'DELETE'}); } finally { sessionStorage.removeItem('ic_postings_token'); } }
  };
  root.ICStudentApi = {
    registerAlumni: data => request('/api/auth/alumni/register', {method: 'POST', body: JSON.stringify(data), studentAuth: true}),
    requestAlumni: () => request('/api/student/alumni-request', {method: 'POST', body: '{}', studentAuth: true}),
    deletionRequest: () => request('/api/student/deletion-request', {studentAuth: true}),
    requestDeletion: () => request('/api/student/deletion-request', {method: 'POST', body: '{}', studentAuth: true}),
    postings: async () => (await request('/api/student/postings', {studentAuth: true})).postings,
    placementDocuments: () => request('/api/student/placement/documents', {studentAuth:true}),
    placementDocument: kind => request('/api/student/placement/documents/'+encodeURIComponent(kind), {studentAuth:true}),
    reports: () => request('/api/student/reports', {studentAuth:true}),
    submitReport: (id,raw) => request('/api/student/tasks/'+encodeURIComponent(id)+'/report', {method:'POST',body:JSON.stringify({raw}),studentAuth:true}),
    tasks: () => request('/api/student/tasks', {studentAuth:true}),
    attendance: () => request('/api/student/attendance', {studentAuth:true}),
    attendanceChallenge: () => request('/api/student/attendance/challenge', {method:'POST',studentAuth:true}),
    clock: data => request('/api/student/attendance/clock', {method:'POST',body:JSON.stringify(data),studentAuth:true}),
    explainAttendance: data => request('/api/student/attendance/explanation', {method:'PUT',body:JSON.stringify(data),studentAuth:true}),
    placements: () => request('/api/student/placements', {studentAuth:true}),
    applications: () => request('/api/student/applications', {studentAuth:true}),
    apply: postingId => request('/api/student/applications', {method:'POST', body:JSON.stringify({postingId}), studentAuth:true}),
    register: data => request('/api/auth/student/register', {method: 'POST', body: JSON.stringify(data), studentAuth: true}),
    login: (email, password) => request('/api/auth/student/login', {method: 'POST', body: JSON.stringify({email, password}), studentAuth: true}),
    me: () => request('/api/auth/student/me', {studentAuth: true}),
    makeResumeCode: () => request('/api/student/resume-codes', {method:'POST'}),
    resumeCodes: () => request('/api/student/resume-codes'),
    withdrawResumeCode: code => request('/api/student/resume-codes/withdraw', {method:'POST', body:JSON.stringify({code})}),
    resumeDisplay: () => request('/api/student/resume-bullets/display', {studentAuth:true}),
    matchProfile: () => request('/api/student/match-profile', {studentAuth:true}),
    chooseResumeDisplay: (order, hidden) => request('/api/student/resume-bullets/display', {method:'PUT', body:JSON.stringify({order, hidden}), studentAuth:true}),
    resumeBullets: taskId => request('/api/student/resume-bullets?task_id='+encodeURIComponent(taskId), {studentAuth:true}),
    askCorrection: data => request('/api/student/resume-corrections', {method:'POST', body:JSON.stringify(data), studentAuth:true}),
    saveResume: data => request('/api/student/resume', {method: 'PUT', body: JSON.stringify(data), studentAuth: true}),
    savePhoto: avatar => request('/api/student/profile/photo', {method: 'PUT', body: JSON.stringify({avatar}), studentAuth: true}),
    logout: async () => { try { await request('/api/auth/student/session', {method: 'DELETE', studentAuth: true}); } finally { sessionStorage.removeItem('ic_student_token'); } }
  };
  const coordinatorRequest = (path, options = {}) => request(path, {...options, coordinatorAuth: true});
  const vaultRequest=(path,options={},kind='letters')=>{
    const role=JSON.parse(localStorage.getItem('ic_session') || '{}').role;
    const route=role==='partnercompany'?'partner':role;
    if(!['student','coordinator','partner'].includes(route))throw new Error('Sign in to open this vault.');
    return request('/api/'+route+'/vault/'+kind+path,{...options,studentAuth:route==='student',coordinatorAuth:route==='coordinator'});
  };
  root.ICVaultApi={
    list:(company,code)=>vaultRequest('?company='+encodeURIComponent(company)+'&class_code='+encodeURIComponent(code)),
    upload:data=>vaultRequest('',{method:'POST',body:JSON.stringify(data)}),
    read:id=>vaultRequest('/'+encodeURIComponent(id)),
    remove:id=>vaultRequest('/'+encodeURIComponent(id),{method:'DELETE'}),
    verify:(id,version)=>vaultRequest('/'+encodeURIComponent(id)+'/verify',{method:'POST',body:JSON.stringify({version})}),
    // Partner agreements (MOA / MOU): one record per signed document, each with the date it is valid until.
    agreements:(company,code)=>vaultRequest('?company='+encodeURIComponent(company)+'&class_code='+encodeURIComponent(code),{},'agreements'),
    uploadAgreement:data=>vaultRequest('',{method:'POST',body:JSON.stringify(data)},'agreements'),
    readAgreement:id=>vaultRequest('/'+encodeURIComponent(id),{},'agreements'),
    removeAgreement:id=>vaultRequest('/'+encodeURIComponent(id),{method:'DELETE'},'agreements'),
    verifyAgreement:id=>vaultRequest('/'+encodeURIComponent(id)+'/verify',{method:'POST'},'agreements'),
    // Changing a file the other side controls: ask, then the other side approves or declines.
    requests:(company,code)=>vaultRequest('?company='+encodeURIComponent(company)+'&class_code='+encodeURIComponent(code),{},'requests'),
    askChange:data=>vaultRequest('',{method:'POST',body:JSON.stringify(data)},'requests'),
    answerChange:(id,decision)=>vaultRequest('/'+encodeURIComponent(id)+'/decision',{method:'POST',body:JSON.stringify({decision})},'requests')
  };
  root.ICNotificationApi = {
    list: role => request('/api/'+role+'/notifications',{studentAuth:role==='student',coordinatorAuth:role==='coordinator'}),
    read: (role,ids) => request('/api/'+role+'/notifications/read',{method:'POST',body:JSON.stringify({ids}),studentAuth:role==='student',coordinatorAuth:role==='coordinator'})
  };
  root.ICCoordinatorApi = {
    audit: code => coordinatorRequest('/api/coordinator/audit?class_code='+encodeURIComponent(code)),
    register: data => coordinatorRequest('/api/auth/coordinator/register', {method: 'POST', body: JSON.stringify(data)}),
    login: (email, password) => coordinatorRequest('/api/auth/coordinator/login', {method: 'POST', body: JSON.stringify({email, password})}),
    state: () => coordinatorRequest('/api/coordinator/state'),
    savePhoto: avatar => coordinatorRequest('/api/coordinator/profile/photo', {method: 'PUT', body: JSON.stringify({avatar})}),
    reports: () => coordinatorRequest('/api/coordinator/reports'),
    resumeBullets: id => coordinatorRequest('/api/coordinator/resume-bullets?task_id='+encodeURIComponent(id)),
    useSkippedSentence: id => coordinatorRequest('/api/coordinator/resume-skipped/'+encodeURIComponent(id)+'/bullet', {method:'POST'}),
    checkResumeCode: code => coordinatorRequest('/api/coordinator/resume-codes/check', {method:'POST', body:JSON.stringify({code})}),
    reportChecks: (taskId,email) => coordinatorRequest('/api/coordinator/tasks/'+encodeURIComponent(taskId)+'/report-checks?email='+encodeURIComponent(email)),
    checkBullet: (id,text) => coordinatorRequest('/api/coordinator/resume-bullets/'+encodeURIComponent(id)+'/check', {method:'POST', body:JSON.stringify({text})}),
    decideBullet: (id,data) => coordinatorRequest('/api/coordinator/resume-bullets/'+encodeURIComponent(id), {method:'PUT',body:JSON.stringify(data)}),
    correctBullet: (id,action,data) => coordinatorRequest('/api/coordinator/resume-bullets/'+encodeURIComponent(id)+'/'+encodeURIComponent(action), {method:'POST',body:JSON.stringify(data)}),
    declineCorrection: (id,answer) => coordinatorRequest('/api/coordinator/resume-corrections/'+encodeURIComponent(id)+'/decline', {method:'POST',body:JSON.stringify({answer})}),
    reviewReport: (id,data) => coordinatorRequest('/api/coordinator/tasks/'+encodeURIComponent(id)+'/report', {method:'PUT',body:JSON.stringify(data)}),
    tasks: () => coordinatorRequest('/api/coordinator/tasks'),
    saveTask: (data,id) => coordinatorRequest('/api/coordinator/tasks'+(id?'/'+encodeURIComponent(id):''), {method:id?'PUT':'POST',body:JSON.stringify(data)}),
    deleteTask: id => coordinatorRequest('/api/coordinator/tasks/'+encodeURIComponent(id), {method:'DELETE'}),
    attendance: () => coordinatorRequest('/api/coordinator/attendance'),
    reviewAttendance: data => coordinatorRequest('/api/coordinator/attendance/review', {method:'PUT',body:JSON.stringify(data)}),
    holidays: code => coordinatorRequest('/api/coordinator/holidays?class_code='+encodeURIComponent(code)),
    addHoliday: data => coordinatorRequest('/api/coordinator/holidays', {method:'POST',body:JSON.stringify(data)}),
    deleteHoliday: (code,date) => coordinatorRequest('/api/coordinator/holidays/'+encodeURIComponent(code)+'/'+encodeURIComponent(date), {method:'DELETE'}),
    placements: () => coordinatorRequest('/api/coordinator/placements'),
    agreements: () => coordinatorRequest('/api/coordinator/agreements'),
    // Partner companies without an account: the coordinator lists them, posts for them and records their answers.
    companies: () => coordinatorRequest('/api/coordinator/companies'),
    addCompany: data => coordinatorRequest('/api/coordinator/companies', {method:'POST',body:JSON.stringify(data)}),
    updateCompany: (id, data) => coordinatorRequest('/api/coordinator/companies/'+encodeURIComponent(id), {method:'PUT',body:JSON.stringify(data)}),
    removeCompany: id => coordinatorRequest('/api/coordinator/companies/'+encodeURIComponent(id), {method:'DELETE'}),
    companyPostings: id => coordinatorRequest('/api/coordinator/companies/'+encodeURIComponent(id)+'/postings'),
    saveCompanyPosting: (company, data, id) => coordinatorRequest('/api/coordinator/companies/'+encodeURIComponent(company)+'/postings'+(id?'/'+encodeURIComponent(id):''), {method:id?'PUT':'POST',body:JSON.stringify(data)}),
    decideApplication: (id, status) => coordinatorRequest('/api/coordinator/applications/'+encodeURIComponent(id), {method:'PUT',body:JSON.stringify({status})}),
    completePlacement: email => coordinatorRequest('/api/coordinator/placements/complete', {method:'POST',body:JSON.stringify({email})}),
    programHours: () => coordinatorRequest('/api/coordinator/program-hours'),
    setProgramHours: hours => coordinatorRequest('/api/coordinator/program-hours', {method:'PUT',body:JSON.stringify({requiredHours: hours})}),
    confirmDeployment: (id, data) => coordinatorRequest('/api/coordinator/applications/' + encodeURIComponent(id) + '/deployment', {method:'POST',body:JSON.stringify(data)}),
    applications: () => coordinatorRequest('/api/coordinator/applications'),
    partners: () => coordinatorRequest('/api/coordinator/partners'),
    decidePartner: (code, email, action) => coordinatorRequest('/api/coordinator/batches/' + encodeURIComponent(code) + '/partners/decision', {method: 'POST', body: JSON.stringify({email, action})}),
    createBatch: data => coordinatorRequest('/api/coordinator/batches', {method: 'POST', body: JSON.stringify(data)}),
    updateBatch: (code, data) => coordinatorRequest('/api/coordinator/batches/' + encodeURIComponent(code), {method: 'PUT', body: JSON.stringify(data)}),
    deleteBatch: code => coordinatorRequest('/api/coordinator/batches/' + encodeURIComponent(code), {method: 'DELETE'}),
    alumniRequests: async code => (await coordinatorRequest('/api/coordinator/alumni-requests?class_code=' + encodeURIComponent(code))).requests,
    decideAlumni: (id, action) => coordinatorRequest('/api/coordinator/alumni-requests/' + encodeURIComponent(id) + '/decision', {method: 'POST', body: JSON.stringify({action})}),
    deletionRequests: async code => (await coordinatorRequest('/api/coordinator/deletion-requests?class_code=' + encodeURIComponent(code))).requests,
    decideDeletion: (id, action, reason) => coordinatorRequest('/api/coordinator/deletion-requests/' + encodeURIComponent(id) + '/decision', {method: 'POST', body: JSON.stringify({action, reason: reason || ''})}),
    decide: (code, email, action) => coordinatorRequest('/api/coordinator/batches/' + encodeURIComponent(code) + '/students/decision', {method: 'POST', body: JSON.stringify({email, action})}),
    logout: async () => { try { await coordinatorRequest('/api/auth/coordinator/session', {method: 'DELETE'}); } finally { sessionStorage.removeItem('ic_coordinator_token'); } }
  };
})(window);
