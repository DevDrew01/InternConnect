// Resume bullets of one database report: drafted from the approved report, approved or rejected here, then locked.
// A locked decision is corrected openly: withdraw or replace an approved bullet, reopen a rejected one (PLAN.md Phase 16, step 16F).
(function(){
    const RATINGS = [['accuracy', 'Accuracy'], ['clarity', 'Clarity'], ['professionalism', 'Professionalism']];
    const note = (text) => '<p class="text-[12.5px] text-slate-500">' + esc(text) + '</p>';
    let shown = '';   // the report on screen, so a slow answer never fills another intern's panel

    const chips = (skills) => skills.length ? '<div class="flex flex-wrap gap-1.5 mt-2">' + skills.map(s => '<span class="tag-chip">' + esc(s) + '</span>').join('') + '</div>' : '';
    const source = (bullet) => '<p class="text-[11px] text-slate-400 mt-1.5">From the report: “' + esc(bullet.source) + '”</p>';

    // What the server's check found for a bullet that was approved (resume_seals.py).
    function sealNote(state){
        if(!state) return '';
        if(state === 'intact') return '<p class="text-[11px] text-emerald-700 mt-1"><i class="fa-solid fa-shield-halved mr-1"></i>Seal verified</p>';
        if(state === 'withdrawn') return '<p class="text-[11px] text-slate-500 mt-1"><i class="fa-solid fa-shield-halved mr-1"></i>Seal verified · withdrawal on record</p>';
        const reason = state === 'unsealed' ? 'No seal was recorded for this approval.' : state === 'missing' ? 'This bullet was changed after it was approved.'
            : state === 'changed' ? 'The stored bullet no longer matches what was approved.'
            : state.startsWith('correction') ? 'Its withdrawal record was changed outside the app.' : 'The seal does not match the audit trail.';
        return '<p role="alert" class="text-[11.5px] font-semibold text-red-600 mt-1"><i class="fa-solid fa-triangle-exclamation mr-1"></i>' + reason + ' It is kept off the resume.</p>';
    }

    const CORRECTED = {withdrawn: 'Withdrawn', replaced: 'Replaced', reopened: 'Reopened'};
    const button = (action, label, tone) => '<button type="button" data-correct="' + action + '" class="text-[12px] font-semibold px-3 py-1.5 rounded-md border transition '
        + (tone === 'red' ? 'text-red-600 bg-red-50 hover:bg-red-100 border-red-200' : 'text-sky-700 bg-sky-50 hover:bg-sky-100 border-sky-200') + '">' + label + '</button>';

    // The intern's open correction request about a bullet or a left-out sentence. Doing what is asked closes it; Decline needs an answer.
    function requestNote(request){
        if(!request) return '';
        return '<div class="mt-2 border border-sky-200 bg-sky-50 rounded-lg p-2.5" data-request="' + Number(request.id) + '">'
            + '<p class="text-[12px] text-slate-700 break-words"><i class="fa-regular fa-comment mr-1"></i><strong>The intern asks</strong> (' + esc(formatDate(request.on)) + '): “' + esc(request.message) + '”</p>'
            + '<div class="flex items-center gap-2 mt-1.5">' + button('decline', 'Decline request', 'red') + '<span class="text-[11px] text-slate-500">Or make the change: that answers it.</span></div>'
            + '<div data-form></div></div>';
    }

    function decidedCard(bullet){
        const approved = bullet.status === 'Approved', fix = bullet.correction;
        const scores = RATINGS.filter(([key]) => bullet[key]).map(([key, label]) => label + ' ' + bullet[key] + '/5');
        if(bullet.unsupported) scores.push('Draft had an unsupported claim');
        const shown = approved && !(fix && fix.action !== 'reopened');
        const label = fix ? CORRECTED[fix.action] : bullet.status;
        const actions = fix ? '' : approved && ['intact', 'unsealed'].includes(bullet.seal) ? button('withdraw', 'Withdraw') + button('replace', 'Replace')
            : !approved ? button('reopen', 'Reopen') : '';
        return '<div class="bg-white border border-slate-200 rounded-lg p-3" data-decided="' + Number(bullet.id) + '">'
            + '<div class="flex items-start justify-between gap-3"><p class="' + (shown ? 'text-slate-700' : 'text-slate-400 line-through') + '">' + esc(bullet.text) + '</p>'
            + '<span class="text-[10.5px] font-semibold px-2 py-0.5 rounded-full border whitespace-nowrap ' + (fix ? 'text-slate-600 bg-slate-100 border-slate-200' : approved ? 'text-emerald-700 bg-emerald-50 border-emerald-200' : 'text-red-600 bg-red-50 border-red-200') + '">'
            + '<i class="fa-solid fa-lock mr-1"></i>' + esc(label) + '</span></div>' + source(bullet)
            + (bullet.editReason ? '<p class="text-[11px] text-slate-500 mt-1">Reason for the edit: ' + esc(bullet.editReason) + '</p>' : '')
            + (scores.length ? '<p class="text-[11px] text-slate-500 mt-1">' + esc(scores.join(' · ')) + '</p>' : '') + sealNote(bullet.seal)
            + (fix ? '<p class="text-[11.5px] text-slate-600 mt-1"><i class="fa-solid fa-rotate-left mr-1"></i>' + esc(label + ' on ' + formatDate(fix.on) + (fix.action === 'reopened' ? ' as a new bullet' : fix.action === 'replaced' ? ' by a new bullet' : '') + ': ' + fix.reason) + '</p>' : '')
            + requestNote(bullet.request)
            + (actions ? '<div class="flex gap-2 mt-2.5">' + actions + '</div><div data-form></div>' : '') + '</div>';
    }

    // The small form under a decided bullet or a request: a reason, and for Replace the new text with its warnings.
    function correctionForm(action, text){
        const what = {withdraw: 'Why is this bullet withdrawn?', replace: 'Why is it replaced?', reopen: 'Why is it reopened?', decline: 'Answer for the intern: why no change?'}[action];
        return '<div class="mt-2 border border-slate-200 bg-slate-50 rounded-lg p-2.5 space-y-2">'
            + (action === 'replace' ? '<textarea data-new-text rows="2" maxlength="500" aria-label="New text of the bullet" class="w-full border border-slate-300 rounded-md px-3 py-2 text-[13px] bg-white focus:outline-none focus:ring-2 focus:ring-sky-400">' + esc(text) + '</textarea><div data-new-warnings aria-live="polite"></div>' : '')
            + '<input data-why maxlength="300" aria-label="' + esc(what) + '" placeholder="' + esc(what + ' (10 characters or more)') + '" class="w-full border border-slate-300 rounded-md px-3 py-2 text-[12.5px] bg-white focus:outline-none focus:ring-2 focus:ring-sky-400">'
            + '<p class="text-[11px] text-slate-500">' + (action === 'decline' ? 'The intern sees this answer.' : 'The old bullet stays stored with its seal. The intern and the audit trail see this reason.') + '</p>'
            + '<div class="flex gap-2"><button type="button" data-confirm class="text-[12px] font-semibold text-white bg-sky-600 hover:bg-sky-700 px-3 py-1.5 rounded-md transition">'
            + ({withdraw: 'Withdraw bullet', replace: 'Replace bullet', reopen: 'Reopen bullet', decline: 'Decline request'})[action] + '</button>'
            + '<button type="button" data-cancel class="text-[12px] font-semibold text-slate-600 hover:underline px-2">Cancel</button></div></div>';
    }

    // What the server marked in the bullet (app-service/resume_warnings.py). One tick covers the words of the report; words an edit adds need a short reason.
    function warningBox(text, warnings, skillsChecked){
        if((!warnings || !warnings.length) && skillsChecked !== false) return '';
        const chars = Array.from(text);   // the server counts whole characters, so an emoji is one
        let at = 0, marked = '';
        warnings.filter(w => w.end > w.start).forEach(w => {
            marked += esc(chars.slice(at, w.start).join('')) + '<mark class="rounded px-0.5 ' + (w.blocks ? 'bg-red-100 text-red-700' : 'bg-amber-100 text-amber-800') + '">' + esc(chars.slice(w.start, w.end).join('')) + '</mark>';
            at = w.end;
        });
        marked += esc(chars.slice(at).join(''));
        const tick = w => !w.blocks && !['new word', 'removed', 'left out'].includes(w.kind);
        const line = w => '<li class="' + (w.blocks ? 'text-red-600 font-semibold' : 'text-slate-600') + '">' + (w.text ? '“' + esc(w.text) + '”: ' : '') + esc(w.reason) + (w.blocks ? ' Remove it before approving.' : '') + '</li>';
        return '<div class="mt-2 border border-amber-200 bg-amber-50 rounded-lg p-3"><p class="text-[12.5px] text-slate-700 break-words">' + marked + '</p>'
            + '<ul class="text-[11.5px] mt-1.5 space-y-1">' + warnings.map(line).join('') + '</ul>'
            + (warnings.some(tick) ? '<label class="text-[12px] font-semibold text-slate-700 flex items-center gap-1.5 mt-2"><input type="checkbox" data-checked>I checked this with the report</label>' : '')
            + (skillsChecked === false ? '<p class="text-[11.5px] text-red-600 mt-2">The AI service is not available, so the skills in this edit cannot be checked. Try again later, or keep the draft unchanged.</p>' : '') + '</div>';
    }

    function pendingCard(bullet){
        const id = Number(bullet.id);
        const rating = ([key, label]) => '<label class="text-[11px] text-slate-500 flex items-center gap-1">' + label
            + '<select data-rating="' + key + '" class="border border-slate-300 rounded-md px-1.5 py-1 text-[12px] bg-white"><option value="">–</option>'
            + [1, 2, 3, 4, 5].map(n => '<option>' + n + '</option>').join('') + '</select></label>';
        return '<div class="bg-white border border-slate-200 rounded-lg p-3" data-bullet="' + id + '">'
            + '<textarea data-text rows="2" maxlength="500" aria-label="Resume bullet" class="w-full border border-slate-300 rounded-md px-3 py-2 text-[13px] focus:outline-none focus:ring-2 focus:ring-sky-400">' + esc(bullet.text) + '</textarea>'
            + '<div data-warnings aria-live="polite">' + warningBox(bullet.text, bullet.warnings) + '</div>'
            + '<input data-reason maxlength="300" aria-label="Reason for the edit" placeholder="Why is this edit right? (10 characters or more)" class="hidden w-full border border-slate-300 rounded-md px-3 py-2 text-[12.5px] mt-2 focus:outline-none focus:ring-2 focus:ring-sky-400">' + source(bullet) + chips(bullet.skills)
            + '<div class="flex flex-wrap items-center gap-3 mt-2.5">' + RATINGS.map(rating).join('')
            + '<label class="text-[11px] text-slate-500 flex items-center gap-1.5"><input type="checkbox" data-unsupported>Draft claims something the report does not say</label></div>'
            + '<div class="flex gap-2 mt-2.5">'
            + '<button type="button" data-decide="Approved" class="text-[12px] font-semibold text-white bg-emerald-500 hover:bg-emerald-600 px-3 py-1.5 rounded-md transition"><i class="fa-solid fa-check mr-1.5"></i>Approve bullet</button>'
            + '<button type="button" data-decide="Rejected" class="text-[12px] font-semibold text-red-600 bg-red-50 hover:bg-red-100 border border-red-200 px-3 py-1.5 rounded-md transition"><i class="fa-solid fa-xmark mr-1.5"></i>Reject</button>'
            + '</div></div>';
    }

    // Why the drafting rules left a sentence out (ai-service/resume_drafting.py REASONS).
    const REASONS = {question: 'It is a question.', language: 'It is not fully in English.', negative: 'It says something did not happen.',
        planned: 'It is a plan, not finished work.', unfinished: 'The work may not be finished.', mixed: 'The second part may change the meaning.',
        opinion: 'It is a feeling or a comment.', passive: 'It says what was done to the intern, such as training.',
        'other person': 'It is not clear that the intern did this.', 'no task': 'No clear task was found.', long: 'It is too long or holds several tasks.',
        duplicate: 'The same task is already listed.', limit: 'The report already has 8 bullets.', 'too many': 'The report is very long.'};

    function leftOutList(items){
        if(!items.length) return '';
        return '<details' + (items.some(s => s.request) ? ' open' : '') + ' class="bg-white border border-slate-200 rounded-lg p-3"><summary class="text-[12.5px] font-semibold text-slate-700">Left out of this report (<span data-count>' + items.length + '</span>)</summary><ul class="mt-2 space-y-2">'
            + items.map(s => '<li><div class="flex items-start justify-between gap-3"><div class="min-w-0"><p class="text-slate-700 break-words">“' + esc(s.source) + '”</p><p class="text-[11px] text-slate-400">' + esc(REASONS[s.reason] || 'Left for you to decide.') + '</p></div>'
                + (s.usable ? '<button type="button" data-use-sentence="' + Number(s.id) + '" class="text-[12px] font-semibold text-sky-600 hover:underline whitespace-nowrap">Use this sentence</button>' : '') + '</div>' + requestNote(s.request) + '</li>').join('')
            + '</ul></details>';
    }

    async function render(box, taskId, sub){
        const key = taskId + '|' + sub.email + '|' + sub.status;
        shown = key;
        box.className = 'space-y-2.5 text-[13px] text-slate-700';
        if(sub.status !== 'Verified'){ box.innerHTML = note('Resume bullets are drafted after you approve this report.'); return; }
        box.innerHTML = note('Drafting resume bullets…');
        const retry = (message) => {
            box.innerHTML = note(message) + '<button type="button" data-retry class="text-[12px] font-semibold text-sky-600 hover:underline">Try again</button>';
            box.querySelector('[data-retry]').addEventListener('click', () => render(box, taskId, sub));
        };
        let result;
        try{ result = await window.ICCoordinatorApi.resumeBullets(taskId); }
        catch(error){ if(shown === key) retry(error.message || 'Could not load the resume bullets.'); return; }
        if(shown !== key) return;
        if((result.writing || []).includes(sub.email)) return retry('The bullets are still being written on the server. Try again in a minute.');
        if(!result.drafted.includes(sub.email)) return retry('The AI service is not available, so bullets are not drafted yet.');
        const bullets = result.bullets.filter(b => b.email === sub.email);
        const leftOut = (result.skipped || []).filter(s => s.email === sub.email);
        const reload = async () => { if(shown === key) await render(box, taskId, sub); };
        if(!bullets.length && !leftOut.length){ box.innerHTML = note('No task statement was found in this report, so no bullet was drafted.'); return; }
        box.innerHTML = '<div data-cards class="space-y-2.5">' + (bullets.length ? bullets.map(b => b.status === 'Pending' ? pendingCard(b) : decidedCard(b)).join('') : note('No bullet was drafted from this report. The sentences below were left out.')) + '</div>'
            + (bullets.some(b => b.status === 'Pending') || leftOut.length ? note('Only approved bullets reach the intern’s resume. A decision is locked: to correct it later, withdraw, replace or reopen the bullet with a reason.') : '')
            + leftOutList(leftOut);

        function wire(card){
            const area = card.querySelector('[data-text]');
            const place = card.querySelector('[data-warnings]');
            const bullet = bullets.find(b => String(b.id) === card.dataset.bullet);
            let warnings = bullet.warnings || [], checkedText = area.value, timer = 0;
            const reason = card.querySelector('[data-reason]');
            const unsupported = card.querySelector('[data-unsupported]');
            const needsReason = () => unsupported.checked || warnings.some(w => w.needsReason);
            const showReason = () => reason.classList.toggle('hidden', !needsReason());
            unsupported.addEventListener('change', showReason);
            const keys = list => JSON.stringify(list.map(w => w.key).sort());
            // Asks the server about an edited text. The tick stays only while the warnings are the same.
            async function refresh(){
                const text = area.value;
                if(text === checkedText) return;
                const result = text.trim() ? await window.ICCoordinatorApi.checkBullet(card.dataset.bullet, text) : {text, warnings: []};
                if(area.value !== text) return;
                const ticked = place.querySelector('[data-checked]')?.checked && keys(result.warnings) === keys(warnings);
                warnings = result.warnings;
                checkedText = result.skillsChecked === false ? null : text;   // null: ask again next time
                place.innerHTML = warningBox(result.text, warnings, result.skillsChecked);
                showReason();
                if(ticked) place.querySelector('[data-checked]').checked = true;
            }
            area.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => refresh().catch(() => {}), 500); });
            card.querySelectorAll('[data-decide]').forEach(button => button.addEventListener('click', async () => {
                const body = {status: button.dataset.decide, text: card.querySelector('[data-text]').value.trim(),
                    unsupported: unsupported.checked};
                card.querySelectorAll('[data-rating]').forEach(select => { if(select.value) body[select.dataset.rating] = Number(select.value); });
                if(body.status === 'Approved' && !body.text) return showToast('Write the bullet before approving it.', 'warn');
                const buttons = card.querySelectorAll('[data-decide]');
                buttons.forEach(b => b.disabled = true);
                try{
                    if(body.status === 'Approved'){
                        clearTimeout(timer);
                        await refresh();
                        const tick = place.querySelector('[data-checked]');
                        const stop = warnings.some(w => w.blocks) ? 'Remove the red words before approving.' : tick && !tick.checked ? 'Compare the highlighted words with the report, then tick the box.' : '';
                        if(stop){
                            buttons.forEach(b => b.disabled = false);
                            (warnings.some(w => w.blocks) ? area : tick).focus();
                            return showToast(stop, 'warn');
                        }
                        if(needsReason() && reason.value.trim().length < 10){
                            buttons.forEach(b => b.disabled = false);
                            reason.focus();
                            return showToast('Write a short reason for the edit, at least 10 characters.', 'warn');
                        }
                        body.checked = warnings.map(w => w.key);
                        body.reason = reason.value.trim();
                    }
                    await window.ICCoordinatorApi.decideBullet(card.dataset.bullet, body);
                    showToast(body.status === 'Approved' ? 'Bullet added to the verified resume.' : 'Bullet rejected.', body.status === 'Approved' ? 'success' : 'warn');
                    // Redraw only this card, so edits typed in the other cards are kept.
                    const fresh = (await window.ICCoordinatorApi.resumeBullets(taskId)).bullets.find(b => String(b.id) === card.dataset.bullet);
                    if(fresh && shown === key) card.outerHTML = decidedCard(fresh);
                }catch(error){
                    showToast(error.message || 'Could not save the decision.', 'warn');
                    buttons.forEach(b => b.disabled = false);
                }
            }));
        }
        box.querySelectorAll('[data-bullet]').forEach(wire);

        // Withdraw, replace, reopen and decline: one small form at a time, under the bullet or the request.
        box.querySelectorAll('[data-correct]').forEach(start => start.addEventListener('click', () => {
            const action = start.dataset.correct;
            const holder = action === 'decline' ? start.closest('[data-request]') : start.closest('[data-decided]');
            const place = holder.querySelector(':scope > [data-form]');
            if(place.innerHTML){ place.innerHTML = ''; return; }
            box.querySelectorAll('[data-form]').forEach(other => { other.innerHTML = ''; });
            const bullet = bullets.find(b => String(b.id) === holder.dataset.decided);
            place.innerHTML = correctionForm(action, bullet ? bullet.text : '');
            const why = place.querySelector('[data-why]'), area = place.querySelector('[data-new-text]'), confirm = place.querySelector('[data-confirm]');
            (area || why).focus();
            place.querySelector('[data-cancel]').addEventListener('click', () => { place.innerHTML = ''; });
            let checked = null, warnings = [];   // the text the warnings below belong to
            confirm.addEventListener('click', async () => {
                const reason = why.value.trim();
                if(reason.length < 10){ why.focus(); return showToast('Write a reason of at least 10 characters.', 'warn'); }
                confirm.disabled = true;
                try{
                    if(action === 'decline'){
                        await window.ICCoordinatorApi.declineCorrection(holder.dataset.request, reason);
                        showToast('Request declined. The intern sees your answer.', 'warn');
                    }else if(action === 'replace'){
                        const text = area.value.trim();
                        if(!text){ confirm.disabled = false; area.focus(); return showToast('Write the new text of the bullet.', 'warn'); }
                        const spot = place.querySelector('[data-new-warnings]');
                        if(text !== checked){
                            // Same checks as an edit: show what the server marks, and ask for the tick before sending.
                            const found = await window.ICCoordinatorApi.checkBullet(holder.dataset.decided, text);
                            warnings = found.warnings; checked = found.skillsChecked === false ? null : text;
                            spot.innerHTML = warningBox(found.text, warnings, found.skillsChecked);
                        }
                        const tick = spot.querySelector('[data-checked]');
                        const stop = warnings.some(w => w.blocks) ? 'Remove the red words first.' : tick && !tick.checked ? 'Compare the highlighted words with the report, then tick the box.' : checked === null ? 'The skills in this text cannot be checked now. Try again later.' : '';
                        if(stop){ confirm.disabled = false; return showToast(stop, 'warn'); }
                        await window.ICCoordinatorApi.correctBullet(holder.dataset.decided, 'replace', {text, reason, checked: warnings.map(w => w.key)});
                        showToast('Bullet replaced. The new text is on the verified resume.', 'success');
                    }else{
                        await window.ICCoordinatorApi.correctBullet(holder.dataset.decided, action, {reason});
                        showToast(action === 'withdraw' ? 'Bullet withdrawn from the resume.' : 'Bullet reopened. Decide the new copy below.', action === 'withdraw' ? 'warn' : 'success');
                    }
                    await reload();
                }catch(error){
                    showToast(error.message || 'Could not save the correction.', 'warn');
                    confirm.disabled = false;
                }
            });
        }));

        box.querySelectorAll('[data-use-sentence]').forEach(button => button.addEventListener('click', async () => {
            button.disabled = true;
            try{
                const made = await window.ICCoordinatorApi.useSkippedSentence(button.dataset.useSentence);
                const fresh = (await window.ICCoordinatorApi.resumeBullets(taskId)).bullets.find(b => b.id === made.bulletId);
                if(!fresh || shown !== key) return;
                bullets.push(fresh);
                // Add only the new card, so edits typed in the other cards are kept.
                const cards = box.querySelector('[data-cards]');
                cards.querySelector(':scope > p')?.remove();
                cards.insertAdjacentHTML('beforeend', pendingCard(fresh));
                wire(cards.lastElementChild);
                const list = button.closest('details');
                button.closest('li').remove();
                const left = list.querySelectorAll('li').length;
                if(left) list.querySelector('[data-count]').textContent = left; else list.remove();
                cards.lastElementChild.querySelector('[data-text]').focus();
                showToast('Sentence added as a bullet. Check it, then approve it.', 'success');
            }catch(error){
                showToast(error.message || 'Could not use this sentence.', 'warn');
                button.disabled = false;
            }
        }));
    }

    window.ICResumeBullets = {render, leave: () => { shown = ''; }, reasons: REASONS};
})();
