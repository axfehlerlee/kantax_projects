import {mkdirSync,copyFileSync,existsSync,readFileSync,writeFileSync} from 'node:fs';
import {dirname} from 'node:path';

// Git checkouts have the shared graph in ../src. Direct releases are pre-staged.
for(const file of JSON.parse(readFileSync('graph-files.json','utf8'))){
  if(!/^hr_screener\/(?:[a-z_]+\/)*[a-z_]+\.py$/.test(file)) throw Error('Invalid graph file');
  if(existsSync('../src/hr_screener')){
    mkdirSync(dirname(file),{recursive:true});
    copyFileSync('../src/'+file,file);
  }
  if(!existsSync(file)) throw Error('Missing graph dependency '+file);
}
mkdirSync('public',{recursive:true});
for(const f of ['index.html','analytics.js','style.css','app.js','practice.js','jobs.js','resume.js','kant.jpg','catalog.json'])copyFileSync(f,'public/'+f);
for(const f of ['pdf.min.mjs','pdf.worker.min.mjs'])copyFileSync('node_modules/pdfjs-dist/build/'+f,'public/'+f);
copyFileSync('node_modules/pdfjs-dist/LICENSE','public/pdfjs-license.txt');


writeFileSync('public/example.pdf',Buffer.from(readFileSync('sample.b64','utf8'),'base64'));
