import sys, traceback, runpy
try:
    runpy.run_path('test_order_append.py', run_name='__main__')
except Exception as e:
    with open('real_err.log', 'w', encoding='utf-8') as f:
        traceback.print_exc(file=f)
