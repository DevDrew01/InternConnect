/* Resume codes and reserved section titles (PLAN.md Phase 16, step 16E).
   The server enforces both; this file only explains the title rule before saving and opens the code check window. */
(function(root){
  'use strict';
  // Same letters as LOOK_ALIKES in app-service/student_resume.py: digits, symbols and Cyrillic/Greek letters that imitate Latin ones.
  const LOOK_ALIKES = {'0':'o', '1':'i', '!':'i', '|':'i', 'l':'i', '3':'e', '4':'a', '@':'a', '5':'s', '$':'s', '7':'t', '+':'t',
    'а':'a', 'е':'e', 'ё':'e', 'о':'o', 'р':'p', 'с':'c', 'у':'y', 'х':'x',
    'і':'i', 'ї':'i', 'ј':'j', 'ѕ':'s', 'ԁ':'d', 'һ':'h', 'н':'h', 'т':'t',
    'к':'k', 'м':'m', 'в':'b', 'и':'n', 'ν':'v', 'ο':'o', 'ι':'i', 'ε':'e',
    'τ':'t', 'κ':'k', 'ρ':'p', 'α':'a', 'η':'n', 'ѵ':'v'};
  const RESERVED_TITLE_MESSAGE = 'A section title cannot say "verified", "InternConnect" or "coordinator approved". Only the system\'s own section uses those words.';

  function reservedResumeTitle(title){
    const text = String(title == null ? '' : title).normalize('NFKC').toLowerCase().normalize('NFKD').replace(/\p{M}/gu, '');
    const letters = [...text].map(char => LOOK_ALIKES[char] || char).join('').replace(/[^a-z]/g, '');
    return letters.includes('verif') || letters.includes('internconnect') || (letters.includes('coordinator') && letters.includes('approv'));
  }

  const escape = value => String(value == null ? '' : value).replace(/[&<>"']/g, char => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[char]));
  const day = iso => { const d = new Date(String(iso) + 'T00:00:00'); return isNaN(d) ? String(iso || '') : d.toLocaleDateString('en-US', {month:'short', day:'numeric', year:'numeric'}); };

  // What the check window shows for a server answer. Text is escaped; nothing from the answer becomes markup.
  function resumeCodeResultHtml(result){
    if(result.state === 'withdrawn')
      return '<div class="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5 text-[12.5px] text-amber-800"><i class="fa-solid fa-ban mr-1.5"></i>'
        + 'The intern withdrew this code on ' + escape(day(result.withdrawnOn)) + '. Ask them for a current resume.</div>';
    const lines = result.lines || [];
    return '<div class="text-[11px] font-semibold text-emerald-700 bg-emerald-50 inline-block px-2 py-0.5 rounded-full"><i class="fa-solid fa-circle-check mr-1"></i>Verified by the coordinator</div>'
      + '<div class="mt-2 font-semibold text-slate-900">' + escape(result.name) + '</div>'
      + '<div class="text-[12px] text-slate-500">' + escape([result.program, result.school].filter(Boolean).join(' · ')) + '</div>'
      + '<div class="text-[11.5px] text-slate-400 mt-0.5">Code made on ' + escape(day(result.issuedOn)) + '</div>'
      + (lines.length ? '<ul class="mt-3 space-y-1.5">' + lines.map(line => '<li class="flex gap-2 text-[12.5px] text-slate-700">'
          + '<i class="fa-solid fa-check text-emerald-600 mt-1 text-[11px]"></i><span>' + escape(line.text)
          + (line.current ? '' : ' <span class="text-[10.5px] font-semibold text-amber-700 bg-amber-50 px-1.5 py-0.5 rounded">No longer verified</span>') + '</span></li>').join('') + '</ul>'
        : '<p class="mt-3 text-[12.5px] text-slate-500">This intern had no verified lines when the code was made.</p>')
      + '<p class="mt-3 text-[11.5px] text-slate-500">Compare these lines with the PDF. Anything in its verified section that is not listed here was not verified by the coordinator.</p>';
  }

  function openResumeCodeCheck(api){
    const wrap = document.createElement('div');
    wrap.className = 'fixed inset-0 z-[100] flex items-center justify-center bg-slate-900/50 p-4';
    wrap.innerHTML = '<div role="dialog" aria-modal="true" aria-labelledby="resumeCodeTitle" class="bg-white rounded-xl shadow-2xl w-full max-w-lg p-6 max-h-[90vh] overflow-y-auto">'
      + '<div class="flex items-start justify-between gap-3"><div><h3 id="resumeCodeTitle" class="text-[15px] font-bold text-slate-900">Check a resume code</h3>'
      + '<p class="mt-1 text-[12.5px] text-slate-500">Type the code printed at the bottom of an intern\'s resume PDF to see the lines the coordinator verified.</p></div>'
      + '<button type="button" data-close class="text-slate-400 hover:text-slate-600" aria-label="Close"><i class="fa-solid fa-xmark"></i></button></div>'
      + '<form class="mt-4 flex gap-2"><label for="resumeCodeInput" class="sr-only">Resume code</label>'
      + '<input id="resumeCodeInput" autocomplete="off" maxlength="40" placeholder="ex. ABCD-EFGH-JKLM" class="flex-1 min-w-0 border border-slate-300 rounded-md px-3 py-2 text-[13px] uppercase focus:outline-none focus:ring-2 focus:ring-sky-400">'
      + '<button type="submit" class="text-[12.5px] font-semibold text-white bg-sky-600 hover:bg-sky-700 px-4 py-2 rounded-md transition">Check</button></form>'
      + '<div data-result class="mt-4" aria-live="polite"></div></div>';
    const result = wrap.querySelector('[data-result]'), input = wrap.querySelector('input'), button = wrap.querySelector('[type="submit"]');
    const close = () => { document.removeEventListener('keydown', key, true); wrap.remove(); };
    const key = event => { if(event.key === 'Escape'){ event.preventDefault(); event.stopPropagation(); close(); } };
    wrap.addEventListener('click', event => { if(event.target === wrap || event.target.closest('[data-close]')) close(); });
    wrap.querySelector('form').addEventListener('submit', async event => {
      event.preventDefault();
      if(!input.value.trim() || button.disabled) return;
      button.disabled = true;
      result.innerHTML = '<p class="text-[12.5px] text-slate-500">Checking...</p>';
      try{ result.innerHTML = resumeCodeResultHtml(await api.checkResumeCode(input.value.trim())); }
      catch(error){ result.innerHTML = '<p class="text-[12.5px] text-red-600"><i class="fa-solid fa-circle-xmark mr-1.5"></i>' + escape(error.message || 'Could not check this code. Try again.') + '</p>'; }
      finally{ button.disabled = false; }
    });
    document.addEventListener('keydown', key, true);
    document.body.appendChild(wrap);
    input.focus();
  }

  // Pages mark where the button goes with data-resume-code-check="partner" or "coordinator". Database accounts only.
  function mountResumeCodeCheck(){
    const signedIn = typeof getJSON === 'function' && (getJSON('ic_session', {}) || {}).databaseAccount;
    document.querySelectorAll('[data-resume-code-check]').forEach(spot => {
      const api = spot.dataset.resumeCodeCheck === 'coordinator' ? root.ICCoordinatorApi : root.ICPostingApi;
      if(!signedIn || !api || spot.querySelector('button')) return;
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'text-[12.5px] font-semibold text-slate-700 bg-white border border-slate-300 hover:bg-slate-50 px-3.5 py-2 rounded-md transition whitespace-nowrap';
      button.innerHTML = '<i class="fa-solid fa-shield-halved mr-1.5 text-emerald-600"></i>Check a resume code';
      button.addEventListener('click', () => openResumeCodeCheck(api));
      spot.appendChild(button);
    });
  }

  root.reservedResumeTitle = reservedResumeTitle;
  root.RESERVED_TITLE_MESSAGE = RESERVED_TITLE_MESSAGE;
  root.ICResumeCodes = {reservedResumeTitle, resultHtml: resumeCodeResultHtml, open: openResumeCodeCheck, mount: mountResumeCodeCheck};
  if(typeof document !== 'undefined'){
    if(document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mountResumeCodeCheck);
    else mountResumeCodeCheck();
  }
})(typeof window !== 'undefined' ? window : globalThis);
