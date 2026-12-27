process.env.APP_BUNDLE_IDS = 'com.example.app';
process.env.APP_BINARY_NAMES = 'ExampleApp,ExampleAppWidgets';
import assert from 'node:assert/strict';
import test from 'node:test';
import { createHandler } from '../api/bootstrap.js';
const response = () => ({ status(code) { this.code=code;return this; },setHeader(){},json(body){this.body=body;return this;} });
test('bootstrap seeds adopting app counter once without overwrite',async()=>{
 let saved;
 const storage={async put(path,body,options){assert.equal(path,'build-number.json');assert.equal(options.access,'private');assert.equal(options.allowOverwrite,false);saved=JSON.parse(body);}};
 const handler=createHandler(storage,()=> 'test-secret');
 const res=response();await handler({method:'POST',headers:{authorization:'Bearer test-secret'},body:{build_number:700}},res);
 assert.equal(res.code,201);assert.deepEqual(saved,{build_number:700,reservations:{}});
 const denied=response();await handler({method:'POST',headers:{},body:{build_number:0}},denied);assert.equal(denied.code,401);
});
test('bootstrap rejects invalid seeds and preserves failed storage',async()=>{
 let calls=0;const handler=createHandler({async put(){calls++;throw Error('private details');}},()=> 'secret');
 for(const seed of [-1,9999,1.1,'2']){const res=response();await handler({method:'POST',headers:{authorization:'Bearer secret'},body:{build_number:seed}},res);assert.equal(res.code,400);}
 assert.equal(calls,0);
 const res=response();await handler({method:'POST',headers:{authorization:'Bearer secret'},body:{build_number:8}},res);assert.equal(res.code,503);assert.ok(!JSON.stringify(res.body).includes('private details'));
});

test('an empty installer remains available before the first release', async () => {
  const { createHandler: installer } = await import('../api/installer.js');
  const res={setHeader(){},status(code){this.code=code;return this;},end(body){this.body=body;}};
  await installer({async list(){assert.fail('No history exists yet');}},async()=>null,async()=>'<h1>No releases yet</h1>')({method:'GET'},res);
  assert.equal(res.code,200);assert.equal(res.body,'<h1>No releases yet</h1>');
});
