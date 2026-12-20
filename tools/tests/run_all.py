"""Прогон всех автотестов перед публикацией: python3 tools/tests/run_all.py"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_core
ok = test_core.main()
print('\nИТОГ:', f'всё прошло ({len(test_core.results)})' if ok else f'есть ошибки: {test_core.results.count(False)} из {len(test_core.results)}')
sys.exit(0 if ok else 1)
