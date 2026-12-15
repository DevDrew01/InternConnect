// Sign-up progress: one small bar per page, lit in the selected theme colour up to the current page.
// Intern: choose account type + 3 form pages. Organization has one more page (coordinator or company).
function renderSignupProgress(container, page, pages){
    if(!container) return;
    container.setAttribute('role', 'progressbar');
    container.setAttribute('aria-label', 'Sign-up progress');
    container.setAttribute('aria-valuemin', '1');
    container.setAttribute('aria-valuemax', String(pages));
    container.setAttribute('aria-valuenow', String(page));
    container.setAttribute('aria-valuetext', 'Page ' + page + ' of ' + pages);
    container.replaceChildren(...Array.from({length: pages}, (_, index) => {
        const bar = document.createElement('span');
        if(index < page) bar.className = index === page - 1 ? 'on now' : 'on';
        return bar;
    }));
}

(function initRegistrationProgress(){
    const role = document.body.dataset.role;
    const step = Number(document.querySelector('[id^="tab-register"]')?.id.replace('tab-register', ''));
    if(!role || !step) return;
    // Alumni skip the class code page, so their sign-up has one page less.
    const pages = role === 'student' ? (getDraft().Alumni ? 3 : 4) : 5;
    renderSignupProgress(document.querySelector('[data-signup-progress]'), pages - 3 + step, pages);
    // The chosen (coordinator) or joined (intern, partner) class colour stays while moving between pages.
    if(getDraft().theme) applyTheme(getDraft().theme);
})();
