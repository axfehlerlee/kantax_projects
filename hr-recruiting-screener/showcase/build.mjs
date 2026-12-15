import {mkdirSync,copyFileSync} from 'node:fs';
mkdirSync('public',{recursive:true});
for(const f of ['index.html','analytics.js','style.css','app.js','practice.js','jobs.js','resume.js','kant.jpg','catalog.json'])copyFileSync(f,'public/'+f);
for(const f of ['pdf.min.mjs','pdf.worker.min.mjs'])copyFileSync('node_modules/pdfjs-dist/build/'+f,'public/'+f);
copyFileSync('node_modules/pdfjs-dist/LICENSE','public/pdfjs-license.txt');

import {readFileSync,writeFileSync} from 'node:fs';
writeFileSync('public/example.pdf',Buffer.from(readFileSync('sample.b64','utf8'),'base64'));
