/* ============ The job posting form: partners use it for their own postings, the coordinator for companies without an account ============ */
window.ICPostingForm = (() => {
    const field = 'w-full border border-slate-300 rounded-md px-3 py-2 text-[13px] bg-white focus:outline-none focus:ring-2 focus:ring-sky-400';
    function parseCoordinates(value){
        const match = String(value).trim().match(/^([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*,\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))$/);
        if(!match) return null;
        const lat = Number(match[1]), lng = Number(match[2]);
        return Number.isFinite(lat) && Number.isFinite(lng) && Math.abs(lat) <= 90 && Math.abs(lng) <= 180 ? {lat,lng} : null;
    }
    const blank = (course) => ({type: 'Internship · Onsite', course: course || 'BSCS', requirements: [], skills: []});
    // The fields only; each page adds its own Save and Cancel buttons.
    function html(j){
        const [kind, arr] = (j.type || '').split(' · ');
        const coordinateText = j.coordinates ? j.coordinates.lat + ', ' + j.coordinates.lng : '';
        const opt = (list, v) => list.map(x => '<option' + (x === v ? ' selected' : '') + '>' + x + '</option>').join('');
        const lab = (t, input) => '<label class="block mb-3"><span class="text-[12.5px] font-medium text-slate-600 block mb-1">' + t + '</span>' + input + '</label>';
        return lab('Title', '<input id="psTitle" class="' + field + '" value="' + esc(j.title || '') + '">')
          + '<div class="grid grid-cols-3 gap-2">' + lab('Type', '<select id="psKind" class="' + field + '">' + opt(['Internship', 'Full-time', 'Part-time'], kind) + '</select>') + lab('Setup', '<select id="psArr" class="' + field + '">' + opt(['Onsite', 'Hybrid', 'Remote'], arr) + '</select>') + lab('Course', '<select id="psCourse" class="' + field + '">' + opt([...new Set(Object.values(PROGRAM_COURSE))], j.course) + '</select>') + '</div>'
          + lab('Worksite coordinates', '<div class="flex flex-wrap items-center gap-2"><input id="psCoords" class="' + field + ' min-w-0 flex-1" placeholder="Latitude, Longitude — e.g. 14.3294, 120.9367" value="' + esc(coordinateText) + '" data-source="' + esc(j.coordinates?.source || 'manual') + '"><button type="button" id="psUseGps" class="text-[11.5px] font-semibold text-sky-700 border border-sky-200 hover:bg-sky-50 px-2.5 py-2 rounded-md whitespace-nowrap"><i class="fa-solid fa-location-crosshairs mr-1"></i>Use current location</button></div><span id="psGpsStatus" role="status" class="block text-[10.5px] text-slate-500 mt-1">Paste the actual worksite coordinates. Optional for remote postings. GPS uses this device’s location and may be approximate.</span>')
          + '<div class="text-[11.5px] text-slate-500 -mt-1 mb-3"><a href="https://www.google.com/maps" target="_blank" rel="noopener noreferrer" class="font-medium text-sky-600 hover:underline">Find coordinates on Google Maps <i class="fa-solid fa-arrow-up-right-from-square text-[10px]"></i></a><p class="mt-1">Optional: right-click the worksite, click the coordinates to copy, then paste them here. You can use coordinates from another source.</p></div>'
          + lab('Address / landmark (optional)', '<input id="psLoc" class="' + field + '" placeholder="e.g. Building, street, city" value="' + esc(j.location === coordinateText || j.location === 'Remote' ? '' : (j.location || '')) + '">') + lab('Pay / allowance', '<input id="psPay" class="' + field + '" value="' + esc(j.salary || '') + '">')
          + lab('Description', '<textarea id="psDesc" rows="3" class="' + field + '">' + esc(j.description || '') + '</textarea>') + lab('Requirements (one per line)', '<textarea id="psReq" rows="3" class="' + field + '">' + esc((j.requirements || []).join('\n')) + '</textarea>')
          + lab('Skills to match (comma separated)', '<input id="psSkills" class="' + field + '" placeholder="ex. SQL, Python, Communication" value="' + esc((j.skills || []).map(x => x[0]).join(', ')) + '">')
          + lab('Application deadline', '<input id="psDeadline" type="date" class="' + field + '" value="' + esc(j.deadlineISO || '') + '">');
    }
    // Returns {posting} built from the fields, or {error} saying what to correct. `current` is the posting being edited.
    function read(current){
        const v = (x) => document.getElementById(x).value.trim(), skills = v('psSkills').split(',').map(x => x.trim()).filter(Boolean);
        if(!v('psTitle') || !skills.length) return {error: 'Add the title and at least one skill.'};
        const coordinateInput = document.getElementById('psCoords');
        const parsed = parseCoordinates(v('psCoords'));
        if(v('psCoords') && !parsed) return {error: 'Enter valid coordinates as latitude, longitude. Latitude must be -90 to 90 and longitude -180 to 180.'};
        if(v('psArr') !== 'Remote' && !parsed) return {error: 'Add the actual worksite coordinates for an onsite or hybrid posting.'};
        const coordinates = parsed ? {...parsed, source:coordinateInput.dataset.source || 'manual'} : null;
        const location = v('psLoc') || (parsed ? parsed.lat + ', ' + parsed.lng : 'Remote');
        return {posting: {title: v('psTitle'), type: v('psKind') + ' · ' + v('psArr'), course: v('psCourse'), location, salary: v('psPay'), description: v('psDesc'),
            coordinates, requirements: v('psReq').split('\n').map(x => x.trim()).filter(Boolean), skills: skills.map(x => [x]), deadlineISO: v('psDeadline'),
            deadline: v('psDeadline') ? 'Application deadline: ' + formatDate(v('psDeadline')) : (current.deadline || ''), status: current.status || 'open', postedAt: current.postedAt || todayISO()}};
    }
    document.addEventListener('input', e => {
        if(e.target.id === 'psCoords'){
            e.target.dataset.source = 'manual';
            document.getElementById('psGpsStatus').textContent = 'Coordinates entered manually. Confirm they identify the actual worksite.';
        }
    });
    document.addEventListener('click', (e) => {
        const gpsButton = e.target.closest('#psUseGps');
        if(!gpsButton) return;
        if(!navigator.geolocation) return showToast('Location access is not available in this browser.', 'warn');
        const beforeCapture = document.getElementById('psCoords').value;
        gpsButton.disabled = true;
        gpsButton.innerHTML = '<i class="fa-solid fa-spinner fa-spin mr-1"></i>Getting GPS';
        navigator.geolocation.getCurrentPosition(position => {
            if(!gpsButton.isConnected) return;
            const coordinatesInput = document.getElementById('psCoords');
            if(!coordinatesInput || coordinatesInput.value !== beforeCapture) { gpsButton.disabled = false; gpsButton.textContent = 'Use current location'; return; }
            const lat = position.coords.latitude, lng = position.coords.longitude;
            coordinatesInput.value = lat.toFixed(6) + ', ' + lng.toFixed(6);
            coordinatesInput.dataset.source = 'browser-gps';
            const status = document.getElementById('psGpsStatus');
            const accuracy = Number(position.coords.accuracy);
            if(status) status.textContent = 'Current location captured' + (Number.isFinite(accuracy) ? ' · estimated accuracy ±' + Math.ceil(accuracy) + ' m' : '') + '. Confirm this is the actual worksite before saving.';
            gpsButton.disabled = false;
            gpsButton.innerHTML = '<i class="fa-solid fa-location-crosshairs mr-1"></i>Use current location';
            showToast('Current location captured. Confirm it matches the worksite; desktop location may be approximate.', 'info');
        }, error => {
            if(!gpsButton.isConnected) return;
            const message = error.code === 1 ? 'Allow location access to capture the posting site.' : 'Could not get the location. Try again while at the internship site.';
            gpsButton.disabled = false;
            gpsButton.innerHTML = '<i class="fa-solid fa-location-crosshairs mr-1"></i>Use current location';
            showToast(message, 'warn');
        }, {enableHighAccuracy: true, maximumAge: 0, timeout: 15000});
    });
    return {blank, html, read, parseCoordinates};
})();
