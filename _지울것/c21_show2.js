const fs = require('fs');
const path = require('path');
const src = fs.readFileSync(path.join(__dirname, '..', 'public', 'admin.html'), 'utf8');
const lines = src.split('\n');
const l = lines[1867];
const i = l.indexOf('function tableCsv');
console.log(l.length, i);
console.log(l.slice(Math.max(0, i - 200), i + 1600));
