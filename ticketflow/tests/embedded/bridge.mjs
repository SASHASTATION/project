import { PGlite } from '@electric-sql/pglite';
import readline from 'node:readline';
const db = new PGlite();
await db.waitReady;
const rl = readline.createInterface({input:process.stdin,crlfDelay:Infinity});
for await (const line of rl) {
 try {
  const msg=JSON.parse(line);
  const result=msg.multi ? (await db.exec(msg.sql)).at(-1) : await db.query(msg.sql,msg.params||[]);
  process.stdout.write(JSON.stringify({ok:true,...result})+'\n');
 } catch(e) {process.stdout.write(JSON.stringify({ok:false,error:String(e)})+'\n');}
}
await db.close();
