"""Run with: python3 -m unittest tests/test_check.py"""

import tempfile
import unittest
from pathlib import Path

from tulgey_free_check import check

BAD = {
    ".env": "STRIPE_SECRET_KEY=" + "sk_" + "live_" + "a" * 24,
    "server.js": """
const event = req.body;
if (event.type === "payment_intent.succeeded") ship(event);
stripe.paymentIntents.create({ amount: req.body.amount });
""",
    "supabase/migrations/1.sql": "create table public.orders (id int);",
}
GOOD = {
    ".env.example": "STRIPE_SECRET_KEY=",
    "server.js": """
const event = stripe.webhooks.constructEvent(req.body, signature, secret);
if (event.type === "payment_intent.succeeded") ship(event);
stripe.paymentIntents.create({ amount: priceOf(req.body.item) });
""",
    "supabase/migrations/1.sql": "create table public.orders (id int);\n"
    "alter table public.orders enable row level security;",
}


def kinds(files):
    with tempfile.TemporaryDirectory() as folder:
        for name, text in files.items():
            path = Path(folder) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        problems, _ = check(Path(folder))
        return sorted(problem[3] for problem in problems)


class CheckTest(unittest.TestCase):
    def test_finds_all_five(self):
        self.assertEqual(kinds(BAD), ["env", "key", "notice", "price", "rules"])

    def test_safe_versions_are_quiet(self):
        self.assertEqual(kinds(GOOD), [])

    def test_other_ways_to_leak_a_key(self):
        begin = "-----BEGIN " + "PRIVATE KEY-----"
        for line in (
            "MAILGUN_API_KEY=abcd1234", "RESEND_API_KEY='abcd1234'", "STRIPE_KEY=abcd1234", "DB_PASS=abcd1234",
            "DATABASE_URL=postgres://shop:hunter22@db.example.com/shop",
            "VITE_STRIPE_SECRET_KEY=abcd1234", "NEXT_PUBLIC_SERVICE_ROLE_KEY=abcd1234", "INVITE_SECRET=abcd1234",
            "DB_PASSWORD=12345678", "DB_PASSWORD=2fast4you", "INVITE_TOKEN=abcd1234",
            "SMTP_PASSWD=hunter22", "SSH_PASSPHRASE=hunter22", "ADMIN_PASSCODE=hunter22",
        ):
            self.assertEqual(kinds({".env": line}), ["env"], line)
        self.assertEqual(kinds({"account.json": '{"key": "' + begin + "\\n" + "A" * 40 + '"}'}), ["key"])

    def test_harmless_settings_are_quiet(self):
        for text in (
            "STRIPE_SECRET_KEY=\nPORT=3000", "NEXT_PUBLIC_API_KEY=abcd1234", "MAX_TOKENS=1000",
            "STRIPE_PUBLISHABLE_KEY=abcd1234", "API_KEY=your-key-here", "DATABASE_URL=postgres://a:b@localhost/x",
            "DATABASE_URL=postgres://shop:${DB_PASS}@db.example.com/x", "PASSWORD_TTL=3600", "COMPASS_MODE=north",
            "PASSPORT_MODE=north", "TOKEN_EXPIRES_IN=3600", "API_KEY=yourkeyhere", "SECRET_KEY=changethis",
            "JWT_SECRET=change-in-production", "DATABASE_URL=postgres://postgres:[YOUR-PASSWORD]@db.example.com/x",
        ):
            self.assertEqual(kinds({".env": text}), [], text)

    def test_prices_read_from_the_browser(self):
        for line in (
            "stripe.x({ amount: req.body.items.reduce((sum, item) => sum + item.price * item.qty, 0) });",
            "stripe.x({ amount: req.body.cart.total });",
            "stripe.x({ amount: req.body.items[0].price });",
            "razorpay.orders.create({ amount: req.body.amount });",
            "const { SquareClient } = require('square'); pay({ amount: req.body.amount });",
            "charge({ amount: req.body.amount });",
            "paystack.transaction.initialize({ amount: req.body.amount });",
            "stripe.x({ amount: req.body.items.reduce((sum: number, item: CartItem) => sum + item.price * item.qty, 0) });",
            "app.post('/charge', async (req, res) => { await gateway.transaction.sale({ amount: req.body.amount }); });",
            "exports.chargeCard = async (req, res) => { await gateway.transaction.sale({ amount: req.body.amount }); };",
            "gateway.charges.create({ amount: req.body.amount });",
        ):
            self.assertEqual(kinds({"pay.js": line}), ["price"], line)
        for line in (
            "stripe.x({ amount: req.body.items.reduce((sum, item) => sum + PRICES[item.id] * item.qty, 0) });",
            "stripe.x({ amount: req.body.items.reduce(addServerPrice, 0), metadata: { total: order.total } });",
        ):
            self.assertEqual(kinds({"pay.js": line}), [], line)

    def test_harmless_amounts_are_quiet(self):
        cart = "stripe.paymentIntents.create({ amount: req.body.items.reduce(addServerPrice, 0) });"
        self.assertEqual(kinds({"cart.js": cart}), [])
        self.assertEqual(kinds({"expenses.js": "db.expenses.insert({ amount: req.body.amount });"}), [])
        charged = "db.expenses.insert({ amount: req.body.amount, chargedTo: req.body.card });"
        self.assertEqual(kinds({"expenses.js": charged}), [])

    def test_last_change_to_a_table_wins(self):
        on = "create table orders (id int);\nalter table orders enable row level security;"
        off = "alter table public.orders disable row level security;"
        folder = "supabase/migrations/"
        self.assertEqual(kinds({folder + "1.sql": on, folder + "2.sql": off}), ["rules"])
        self.assertEqual(kinds({folder + "1.sql": on, folder + "2.sql": "drop table orders;"}), [])

    def test_ignore_note(self):
        self.assertEqual(kinds({".env": "# tulgey-ignore\nAPI_KEY=abcd1234"}), [])
        self.assertEqual(kinds({"supabase/1.sql": "create table a (id int); -- tulgey-ignore"}), [])


if __name__ == "__main__":
    unittest.main()
