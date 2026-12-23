"""Title sieves for the daily list articles. Run: python3 test_titles.py"""
from gold_jordan import _is_local_gold_title, _is_roya_list_title

ROYA = {
    "عاجل | التسعيرة الصباحية للذهب في الأردن: عيار 21 عند 73.80 دينار": True,  # 2026-12-23
    "كم سعر الذهب في الأردن اليوم؟ عيار 21 عند 73.60 دينار بالتسعيرة المسائية": True,
    "غرام عيار 21 بـ73.80 دينار في الأردن.. تفاصيل التسعيرة الصباحية للذهب": True,
    "الذهب في الأردن يستقر بالتسعيرة الصباحية: 75.00 دينار لغرام عيار 21": True,
    "صدور التسعيرة المسائية للذهب": True,
    "الذهب عالمياً يرتفع وعيار 21 يترقب": False,
    "بورصة عمان تغلق مرتفعة 0.25%": False,
    "خام برنت يغلق مرتفعاً 3.49%": False,
}
WAKEEL = {
    "انخفاض أسعار الذهب في الأردن الخميس": True,
    "تسعيرة جديدة للذهب في الأردن": True,
    "ارتفاع أسعار الذهب عالميا": False,
}
for check, cases in ((_is_roya_list_title, ROYA), (_is_local_gold_title, WAKEEL)):
    for title, want in cases.items():
        assert check(title) == want, title
print("titles ok")
