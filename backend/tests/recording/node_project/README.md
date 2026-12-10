Small TypeScript/JavaScript scripts the Node recorder tests run (and only these, plus the repo's samples).
They are a project of their own: the tests import a copy of this folder, then record one script at a time
with `node <script>.ts`. No dependency, no npm install.
