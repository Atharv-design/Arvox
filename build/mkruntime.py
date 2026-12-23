import shutil,os,glob
s,d='py','stage/runtime'
for f in ['python.exe','pythonw.exe','python3.dll','python312.dll','vcruntime140.dll','vcruntime140_1.dll','msvcp140.dll','msvcp140_1.dll','msvcp140_2.dll','LICENSE_PYTHON.txt']: shutil.copy(f'{s}/{f}',d)
skip={'site-packages','test','idlelib','tkinter','turtledemo','ensurepip','lib2to3','__pycache__','pydoc_data','venv','unittest','sqlite3','curses','dbm','wsgiref'}
shutil.copytree(f'{s}/Lib',f'{d}/Lib',ignore=lambda p,n:[x for x in n if x in skip or x.endswith('.pyc')])
shutil.copytree(f'{s}/DLLs',f'{d}/DLLs',ignore=lambda p,n:[x for x in n if x.startswith(('_test','_tkinter','_sqlite','tcl','tk')) or x.endswith(('.pdb','.ico'))])
for p in ['libssl*','libcrypto*','ffi*','libffi*','zlib*','libexpat*','liblzma*','bzip2*','libbz2*']:
    for f in glob.glob(f'{s}/Library/bin/{p}.dll'): shutil.copy(f,d); print(os.path.basename(f))
os.makedirs(f'{d}/Lib/site-packages',exist_ok=True)
open(f'{d}/python312._pth','w').write('Lib\nDLLs\nLib\\site-packages\n..\\app\n')
