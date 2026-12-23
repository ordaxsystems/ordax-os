'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {mkdtempSync,rmSync,writeFileSync,readFileSync,statSync,chmodSync}=require('node:fs');
const {tmpdir}=require('node:os');
const {join}=require('node:path');
const {prepareWindowsGitDeletion}=require('./git-cleanup.cjs');

// Direct coverage for the destructive-cleanup primitive (P1.3).
// Only the fail-safe no-op paths are exercised here: they return before any
// chmod/attrib.exe on every platform. The Windows mutation path (readonly
// normalization, junction/hardlink skipping) stays with the Windows gate.
test('prepareWindowsGitDeletion is a no-op for a missing Git directory',()=>{
  const root=mkdtempSync(join(tmpdir(),'ordax-git-cleanup-'));
  try{
    assert.doesNotThrow(()=>prepareWindowsGitDeletion(join(root,'.git')));
  }finally{rmSync(root,{recursive:true,force:true})}
});

test('prepareWindowsGitDeletion refuses a regular file instead of a Git directory',()=>{
  const root=mkdtempSync(join(tmpdir(),'ordax-git-cleanup-'));
  try{
    const file=join(root,'not-a-directory');
    writeFileSync(file,'preserve');
    assert.doesNotThrow(()=>prepareWindowsGitDeletion(file));
    assert.equal(readFileSync(file,'utf8'),'preserve');
  }finally{rmSync(root,{recursive:true,force:true})}
});

test('prepareWindowsGitDeletion does not touch files outside Windows',t=>{
  if(process.platform==='win32')return t.skip('Windows mutation path is covered by the Windows gate');
  const root=mkdtempSync(join(tmpdir(),'ordax-git-cleanup-'));
  try{
    const gitDir=join(root,'.git');
    const object=join(root,'object');
    writeFileSync(object,'preserve');
    chmodSync(object,0o444);
    const before=statSync(object).mode;
    prepareWindowsGitDeletion(gitDir);
    prepareWindowsGitDeletion(root);
    assert.equal(statSync(object).mode,before);
    assert.equal(readFileSync(object,'utf8'),'preserve');
  }finally{
    try{chmodSync(join(root,'object'),0o644)}catch{}
    rmSync(root,{recursive:true,force:true});
  }
});
