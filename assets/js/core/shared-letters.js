/* The same database record supplies company vaults and the student's own files. */
window.ICSharedLetters=(()=>{
  const contexts=new Map();
  const me=()=>getJSON('ic_session',{}) || {};
  const code=()=>me().role==='partnercompany'?me().classCode:activeClassCode();
  const enabled=()=>!!(me().databaseAccount && ['coordinator','partnercompany'].includes(me().role));
  // Document types shared through the database, by their server name.
  const TYPES={endorsement:'Endorsement letter',acceptance:'Acceptance letter',evaluation:'Supervisor evaluation',dtr:'DTR / attendance'};
  const MOA='MOA / MOU';   // company-wide: kept in the Agreements folder, each with the date it is valid until
  const kind=type=>type===MOA?'moa':Object.keys(TYPES).find(name=>TYPES[name]===type);
  async function load(company){
    const batch=code();
    const result=await window.ICVaultApi.list(company,batch);
    let agreements=[];
    // A failure here must not hide the interns' letters.
    try{agreements=(await window.ICVaultApi.agreements(company,batch)).agreements;}
    catch(error){showToast('Agreements could not be loaded. Close and reopen the vault to retry.','warn');}
    let requests=[];
    try{requests=(await window.ICVaultApi.requests(company,batch)).requests;}
    catch(error){showToast('Change requests could not be loaded. Close and reopen the vault to retry.','warn');}
    // What has been asked about a file, and whether this side may now replace it.
    const asked=(target,id)=>{const list=requests.filter(item=>item.target===target && item.targetId===id);return {requests:list,approvedEdit:list.some(item=>item.action==='edit' && item.state==='approved' && item.byMe)};};
    contexts.set(company+'|'+batch,result);
    ensureVault(company);
    updateVault(company,v=>{
      const people=new Map(result.interns.map(person=>[person.email,person]));
      result.files.forEach(file=>people.set(file.email,{id:file.studentId,email:file.email,name:file.studentName}));
      const folders=new Map();
      people.forEach(person=>{
        const duplicate=[...people.values()].filter(other=>other.name===person.name).length>1;
        let folder=v.folders.find(f=>f.internEmail===person.email) || (!duplicate && v.folders.find(f=>f.intern===person.name && !f.internEmail));
        if(!folder){folder={id:'shared-intern-'+person.id,parent:'interns',system:true,intern:person.name,name:duplicate?person.name+' ('+person.email+')':person.name};v.folders.push(folder);}
        folder.internEmail=person.email;folders.set(person.email,folder.id);
      });
      v.files=v.files.filter(file=>!file.sharedLetter);
      result.files.forEach(file=>v.files.push({...file,...asked('letter',file.id),id:'shared-letter-'+file.id,letterId:file.id,sharedLetter:true,folder:folders.get(file.email),type:TYPES[file.kind]}));
      agreements.forEach(file=>v.files.push({...file,...asked('agreement',file.id),id:'shared-moa-'+file.id,agreementId:file.id,sharedLetter:true,agreement:true,canEdit:file.own,version:1,folder:'agreements',type:MOA}));
    });
    return result;
  }
  // The directory cards and the bell show the MOA date, so they are refreshed after an agreement changes.
  async function refreshStatus(){
    if(me().role!=='coordinator' || typeof cacheDatabaseAgreements!=='function')return;
    try{
      cacheDatabaseAgreements((await window.ICCoordinatorApi.agreements()).companies);
      if(typeof renderPartnerGrid==='function')renderPartnerGrid();
      await window.ICNotifications?.load();
    }catch(error){showToast('Saved. Reload the page to see the new MOA status.','info');}
  }
  async function changeAgreement(company,action){await action;await load(company);await refreshStatus();}
  async function save(company,folder,type,file,existing=null,validUntil=''){
    if(kind(type)==='moa'){
      if(!validUntil)throw new Error('Give the date the agreement is valid until.');
      return changeAgreement(company,window.ICVaultApi.uploadAgreement({company,classCode:code(),validUntil,file}));
    }
    const v=ensureVault(company),path=folderPath(v,folder),studentFolder=path.find(item=>item.intern);
    if(!studentFolder)throw new Error('Select this student’s folder to upload their letter.');
    const context=contexts.get(company+'|'+code()) || await load(company);
    const people=context.interns.filter(person=>studentFolder.internEmail?person.email===studentFolder.internEmail:person.name===studentFolder.intern);
    // Retained files can also be replaced after the application is completed.
    const email=existing?.email || (people.length===1?people[0].email:'');
    if(!email)throw new Error('Select the student’s own folder. Their company application must be available first.');
    const previous=existing || context.files.find(item=>item.email===email && item.kind===kind(type));
    await window.ICVaultApi.upload({company,classCode:code(),email,kind:kind(type),file,version:previous?.version || 0});
    await load(company);
  }
  async function verify(company,file){
    if(file.agreement)return changeAgreement(company,window.ICVaultApi.verifyAgreement(file.agreementId));
    await window.ICVaultApi.verify(file.letterId,file.version);await load(company);
  }
  async function read(file){return (await (file.agreement?window.ICVaultApi.readAgreement(file.agreementId):window.ICVaultApi.read(file.letterId))).document;}
  async function remove(company,file){
    if(file.agreement)return changeAgreement(company,window.ICVaultApi.removeAgreement(file.agreementId));
    await window.ICVaultApi.remove(file.letterId);await load(company);
  }
  // Asking the other side to edit or delete a file, and answering such a request.
  async function ask(company,file,action){
    await window.ICVaultApi.askChange({target:file.agreement?'agreement':'letter',id:file.agreement?file.agreementId:file.letterId,action});
    await load(company);
  }
  async function answer(company,file,request,decision){
    await window.ICVaultApi.answerChange(request.id,decision);
    await load(company);
    if(file.agreement)await refreshStatus();
    else await window.ICNotifications?.load();
  }
  return {enabled,kind,load,save,verify,read,remove,ask,answer};
})();
