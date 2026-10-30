import os, shutil
from agent_kit.settings import ROOT, MODEL_KEYS
print('Project:', ROOT)
for key in MODEL_KEYS: print(key + ':', 'configured' if os.getenv(key) else 'not configured')
print('MODEL_API_KEY:', 'configured' if os.getenv('MODEL_API_KEY') else 'not configured')
path=os.getenv('NGSPICE_PATH','')
print('ngspice:', 'found' if shutil.which(path or 'ngspice') else 'not found')
print('Live backend is not implemented; see handbook/STATUS.md.')
