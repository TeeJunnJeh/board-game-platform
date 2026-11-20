"""运行全部单元测试，按测试文件汇总结果。用法 python run_tests.py，加 -v 可以看到每一项。"""

import os
import sys
import time
import unittest
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))


class CountingResult(unittest.TextTestResult):
    """在原有结果的基础上，按测试文件数一数各有多少项"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.per_file = Counter()

    def startTest(self, test):
        super().startTest(test)
        self.per_file[type(test).__module__ + ".py"] += 1


def main():
    verbose = "-v" in sys.argv
    # 从哪个目录运行都行，测试要导入的包就在这个文件旁边
    sys.path.insert(0, HERE)
    suite = unittest.defaultTestLoader.discover(os.path.join(HERE, "tests"))
    runner = unittest.TextTestRunner(resultclass=CountingResult, verbosity=2 if verbose else 0, stream=sys.stdout)
    start = time.perf_counter()
    result = runner.run(suite)
    seconds = time.perf_counter() - start
    failed = {type(t).__module__ + ".py" for t, _ in result.failures + result.errors}
    print("\n测试文件               项数   结果")
    for name, count in sorted(result.per_file.items()):
        print("{:<22} {:>4}   {}".format(name, count, "有失败" if name in failed else "全部通过"))
    bad = len(result.failures) + len(result.errors)
    print("共 {} 项，{}，用时 {:.2f} 秒".format(result.testsRun, "全部通过" if not bad else "失败 {} 项".format(bad), seconds))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
