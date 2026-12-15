/* Word (.docx) exports with the school letterhead (thesis Ch1 Scope: reports "in Word or PDF format using the
   institution's letterhead"). Written in the page, with no library: a .docx is a zip of a few XML parts, stored
   without compression. ICDocx.build(options) gives a Blob; ICDocx.save(options, filename) downloads it.

   options: {title, details: [text], blocks: [...], landscape, footer, accent: 'RRGGBB'}
   blocks:  {type: 'heading', text} | {type: 'para', text, bold} | {type: 'table', head: [text], rows: [[text]]} */
(function () {
    'use strict';

    const CRC_TABLE = (() => {
        const table = new Uint32Array(256);
        for (let n = 0; n < 256; n++) {
            let c = n;
            for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1;
            table[n] = c >>> 0;
        }
        return table;
    })();

    function crc32(bytes) {
        let c = 0xFFFFFFFF;
        for (let i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 0xFF] ^ (c >>> 8);
        return (c ^ 0xFFFFFFFF) >>> 0;
    }

    // A zip archive with stored (uncompressed) entries: what Word needs, nothing more.
    function zip(files) {
        const encoder = new TextEncoder(), parts = [], central = [];
        let offset = 0;
        files.forEach(file => {
            const name = encoder.encode(file.name);
            const data = typeof file.data === 'string' ? encoder.encode(file.data) : file.data;
            const crc = crc32(data);
            const local = new DataView(new ArrayBuffer(30));
            local.setUint32(0, 0x04034b50, true); local.setUint16(4, 20, true); local.setUint16(6, 0x0800, true);
            local.setUint16(8, 0, true); local.setUint16(10, 0, true); local.setUint16(12, 0x0021, true);
            local.setUint32(14, crc, true); local.setUint32(18, data.length, true); local.setUint32(22, data.length, true);
            local.setUint16(26, name.length, true); local.setUint16(28, 0, true);
            parts.push(new Uint8Array(local.buffer), name, data);
            const entry = new DataView(new ArrayBuffer(46));
            entry.setUint32(0, 0x02014b50, true); entry.setUint16(4, 20, true); entry.setUint16(6, 20, true);
            entry.setUint16(8, 0x0800, true); entry.setUint16(10, 0, true); entry.setUint16(12, 0, true); entry.setUint16(14, 0x0021, true);
            entry.setUint32(16, crc, true); entry.setUint32(20, data.length, true); entry.setUint32(24, data.length, true);
            entry.setUint16(28, name.length, true); entry.setUint16(30, 0, true); entry.setUint16(32, 0, true);
            entry.setUint16(34, 0, true); entry.setUint16(36, 0, true); entry.setUint32(38, 0, true); entry.setUint32(42, offset, true);
            central.push(new Uint8Array(entry.buffer), name);
            offset += 30 + name.length + data.length;
        });
        const size = central.reduce((total, part) => total + part.length, 0);
        const end = new DataView(new ArrayBuffer(22));
        end.setUint32(0, 0x06054b50, true); end.setUint16(4, 0, true); end.setUint16(6, 0, true);
        end.setUint16(8, files.length, true); end.setUint16(10, files.length, true);
        end.setUint32(12, size, true); end.setUint32(16, offset, true); end.setUint16(20, 0, true);
        const all = parts.concat(central, [new Uint8Array(end.buffer)]);
        const out = new Uint8Array(all.reduce((total, part) => total + part.length, 0));
        let at = 0;
        all.forEach(part => { out.set(part, at); at += part.length; });
        return out;
    }

    // Text as XML: escaped, and without the control characters XML does not allow.
    function esc(value) {
        return String(value == null ? '' : value)
            .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F￾￿]/g, '')
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    function run(text, style) {
        const s = style || {};
        const props = (s.bold ? '<w:b/>' : '') + (s.color ? `<w:color w:val="${s.color}"/>` : '') + (s.size ? `<w:sz w:val="${s.size}"/>` : '');
        const pieces = String(text == null ? '' : text).split('\n');
        return '<w:r>' + (props ? `<w:rPr>${props}</w:rPr>` : '') +
            pieces.map((piece, i) => (i ? '<w:br/>' : '') + `<w:t xml:space="preserve">${esc(piece)}</w:t>`).join('') + '</w:r>';
    }

    function paragraph(text, style, options) {
        const o = options || {};
        const props = (o.keepNext ? '<w:keepNext/>' : '') +
            (o.rule ? '<w:pBdr><w:bottom w:val="single" w:sz="4" w:space="6" w:color="CBD5E1"/></w:pBdr>' : '') +
            `<w:spacing w:before="${o.before || 0}" w:after="${o.after == null ? 80 : o.after}"/>` +
            (o.align ? `<w:jc w:val="${o.align}"/>` : '');
        return `<w:p><w:pPr>${props}</w:pPr>${text === '' ? '' : run(text, style)}</w:p>`;
    }

    function image(item, id) {
        const cx = Math.round(item.width * 12700), cy = Math.round(item.height * 12700);
        return '<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">' +
            `<wp:extent cx="${cx}" cy="${cy}"/><wp:docPr id="${id}" name="Logo ${id}"/>` +
            '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">' +
            '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">' +
            '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">' +
            `<pic:nvPicPr><pic:cNvPr id="${id}" name="${esc(item.file)}"/><pic:cNvPicPr/></pic:nvPicPr>` +
            `<pic:blipFill><a:blip r:embed="${item.rel}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>` +
            `<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="${cx}" cy="${cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>` +
            '</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>';
    }

    const NONE = '<w:top w:val="nil"/><w:left w:val="nil"/><w:bottom w:val="nil"/><w:right w:val="nil"/><w:insideH w:val="nil"/><w:insideV w:val="nil"/>';
    const LINES = ['top', 'left', 'bottom', 'right', 'insideH', 'insideV'].map(side => `<w:${side} w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>`).join('');

    function letterhead(logos, width) {
        if (!logos.length) return '';
        const half = Math.floor(width / 2);
        const cell = (content, align) => `<w:tc><w:tcPr><w:tcW w:w="${half}" w:type="dxa"/></w:tcPr>` +
            `<w:p><w:pPr><w:spacing w:before="0" w:after="0"/><w:jc w:val="${align}"/></w:pPr>${content}</w:p></w:tc>`;
        return `<w:tbl><w:tblPr><w:tblW w:w="${half * 2}" w:type="dxa"/><w:tblBorders>${NONE}</w:tblBorders><w:tblLayout w:type="fixed"/></w:tblPr>` +
            `<w:tblGrid><w:gridCol w:w="${half}"/><w:gridCol w:w="${half}"/></w:tblGrid><w:tr>` +
            cell(logos[0] ? image(logos[0], 1) : '', 'left') + cell(logos[1] ? image(logos[1], 2) : '', 'right') + '</w:tr></w:tbl>';
    }

    function table(block, width, accent) {
        const head = block.head || [], rows = block.rows && block.rows.length ? block.rows : [[block.empty || 'Nothing to list.'].concat(head.slice(1).map(() => ''))];
        const columns = Math.max(1, head.length || rows[0].length);
        const col = Math.floor(width / columns);
        const cell = (text, header, shade) => `<w:tc><w:tcPr><w:tcW w:w="${col}" w:type="dxa"/>` +
            (header ? `<w:shd w:val="clear" w:color="auto" w:fill="${accent}"/>` : shade ? '<w:shd w:val="clear" w:color="auto" w:fill="F8FAFC"/>' : '') +
            '</w:tcPr>' + paragraph(text, header ? {bold: true, color: 'FFFFFF', size: 17} : {color: '1E293B', size: 17}, {after: 0}) + '</w:tc>';
        const pad = list => list.concat(Array(Math.max(0, columns - list.length)).fill('')).slice(0, columns);
        return `<w:tbl><w:tblPr><w:tblW w:w="${col * columns}" w:type="dxa"/><w:tblBorders>${LINES}</w:tblBorders><w:tblLayout w:type="fixed"/>` +
            '<w:tblCellMar><w:top w:w="50" w:type="dxa"/><w:left w:w="80" w:type="dxa"/><w:bottom w:w="50" w:type="dxa"/><w:right w:w="80" w:type="dxa"/></w:tblCellMar></w:tblPr>' +
            '<w:tblGrid>' + Array(columns).fill(`<w:gridCol w:w="${col}"/>`).join('') + '</w:tblGrid>' +
            (head.length ? '<w:tr><w:trPr><w:tblHeader/></w:trPr>' + pad(head).map(text => cell(text, true)).join('') + '</w:tr>' : '') +
            rows.map((row, i) => '<w:tr><w:trPr><w:cantSplit/></w:trPr>' + pad(row.map(v => v == null ? '' : String(v))).map(text => cell(text, false, i % 2 === 1)).join('') + '</w:tr>').join('') +
            '</w:tbl>' + paragraph('', null, {after: 120});
    }

    function documentXml(options, logos) {
        const landscape = !!options.landscape;
        const pageW = landscape ? 16838 : 11906, pageH = landscape ? 11906 : 16838, margin = 850, width = pageW - margin * 2;
        const accent = /^[0-9A-Fa-f]{6}$/.test(options.accent || '') ? options.accent.toUpperCase() : '0284C7';
        let body = letterhead(logos, width);
        body += paragraph(options.title || '', {bold: true, color: '0F172A', size: 36}, {before: 240, after: 80});
        (options.details || []).forEach((line, i, all) => {
            body += paragraph(line, {color: '475569', size: 18}, {after: i === all.length - 1 ? 240 : 40, rule: i === all.length - 1});
        });
        (options.blocks || []).forEach(block => {
            if (block.type === 'heading') body += paragraph(block.text, {bold: true, color: accent, size: 18}, {before: 160, after: 40, keepNext: true});
            else if (block.type === 'table') body += table(block, width, accent);
            else body += paragraph(block.text, {bold: !!block.bold, color: block.muted ? '64748B' : '1E293B', size: block.size || 22}, {after: block.after == null ? 160 : block.after});
        });
        const section = '<w:sectPr><w:footerReference w:type="default" r:id="rIdFooter"/>' +
            `<w:pgSz w:w="${pageW}" w:h="${pageH}"${landscape ? ' w:orient="landscape"' : ''}/>` +
            `<w:pgMar w:top="720" w:right="${margin}" w:bottom="1000" w:left="${margin}" w:header="400" w:footer="400" w:gutter="0"/></w:sectPr>`;
        return '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" ' +
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" ' +
            'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">' +
            `<w:body>${body}${section}</w:body></w:document>`;
    }

    function footerXml(options) {
        const width = (options.landscape ? 16838 : 11906) - 1700;
        const field = name => '<w:r><w:fldChar w:fldCharType="begin"/></w:r>' +
            `<w:r><w:instrText xml:space="preserve"> ${name} </w:instrText></w:r>` +
            '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>1</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>';
        const grey = {color: '78828F', size: 16};
        return '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
            '<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">' +
            `<w:p><w:pPr><w:tabs><w:tab w:val="right" w:pos="${width}"/></w:tabs><w:spacing w:before="0" w:after="0"/></w:pPr>` +
            run(options.footer || 'InternConnect', grey) + '<w:r><w:tab/></w:r>' + run('Page ', grey) + field('PAGE') + run(' of ', grey) + field('NUMPAGES') +
            '</w:p></w:ftr>';
    }

    const STYLES = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
        '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:docDefaults>' +
        '<w:rPrDefault><w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:eastAsia="Arial" w:cs="Arial"/><w:sz w:val="20"/><w:szCs w:val="20"/><w:lang w:val="en-PH"/></w:rPr></w:rPrDefault>' +
        '<w:pPrDefault><w:pPr><w:spacing w:after="0" w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault>' +
        '</w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style></w:styles>';

    function packageFiles(options, logos) {
        const imageRels = logos.map(item => `<Relationship Id="${item.rel}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/${item.file}"/>`).join('');
        return [
            {name: '[Content_Types].xml', data: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' +
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>' +
                '<Default Extension="xml" ContentType="application/xml"/>' +
                '<Default Extension="png" ContentType="image/png"/><Default Extension="jpeg" ContentType="image/jpeg"/>' +
                '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>' +
                '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>' +
                '<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>' +
                '</Types>'},
            {name: '_rels/.rels', data: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>' +
                '</Relationships>'},
            {name: 'word/_rels/document.xml.rels', data: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
                '<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>' +
                '<Relationship Id="rIdFooter" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>' +
                imageRels + '</Relationships>'},
            {name: 'word/document.xml', data: documentXml(options, logos)},
            {name: 'word/styles.xml', data: STYLES},
            {name: 'word/footer1.xml', data: footerXml(options)}
        ].concat(logos.map(item => ({name: 'word/media/' + item.file, data: item.bytes})));
    }

    // The school's two letterhead logos (the same pictures the PDF exports draw), read from this site.
    async function letterheadLogos(landscape) {
        const images = [window.ICExportLogoLeft, window.ICExportLogoRight];
        if (!images[0] || !images[1] || typeof fetch !== 'function') return [];
        const width = 220 * (landscape ? 1 : 0.9);
        try {
            return await Promise.all(images.map(async (img, i) => {
                let type = '', bytes;
                const inline = /^data:([^;,]+);base64,(.*)$/i.exec(img.src || '');
                if (inline) {
                    type = inline[1].toLowerCase();
                    bytes = Uint8Array.from(atob(inline[2]), ch => ch.charCodeAt(0));
                } else {
                    const answer = await fetch(img.src, {credentials: 'same-origin'});
                    if (!answer.ok) throw new Error('logo ' + answer.status);
                    type = (answer.headers.get('content-type') || '').toLowerCase();
                    bytes = new Uint8Array(await answer.arrayBuffer());
                }
                if (!(bytes[0] === 0x89 && bytes[1] === 0x50) && !(bytes[0] === 0xFF && bytes[1] === 0xD8)) throw new Error('logo is not PNG or JPEG');
                const jpeg = type.includes('jpeg') || type.includes('jpg') || (bytes[0] === 0xFF && bytes[1] === 0xD8);
                const ratio = img.naturalWidth && img.naturalHeight ? img.naturalHeight / img.naturalWidth : 108 / 391;
                return {bytes, file: 'logo' + (i + 1) + (jpeg ? '.jpeg' : '.png'), rel: 'rIdLogo' + (i + 1), width, height: width * ratio};
            }));
        } catch (error) {
            console.warn('Letterhead logos could not be added to the Word file.', error);
            return [];
        }
    }

    async function build(options) {
        const logos = options.logos === false ? [] : await letterheadLogos(options.landscape);
        return new Blob([zip(packageFiles(options, logos))], {type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'});
    }

    async function save(options, filename) {
        const blob = await build(options);
        if (window.ICDownload && window.ICDownload.saveFile) window.ICDownload.saveFile(filename, blob);
        else {
            const link = document.createElement('a');
            link.href = URL.createObjectURL(blob); link.download = filename;
            document.body.appendChild(link); link.click(); link.remove();
            setTimeout(() => URL.revokeObjectURL(link.href), 1000);
        }
        return blob;
    }

    // The theme colour the PDF exports use for headings and table headers, as RRGGBB.
    function accent() {
        try {
            const value = getComputedStyle(document.documentElement).getPropertyValue('--b600').trim().replace('#', '');
            return /^[0-9a-f]{6}$/i.test(value) ? value.toUpperCase() : '0284C7';
        } catch (error) { return '0284C7'; }
    }

    window.ICDocx = {build, save, accent, files: packageFiles, zip, crc32};
})();
