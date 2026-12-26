import json
import sqlite3
import unittest
from order_manager.database import connect
from order_manager.service import OrderService
from order_manager.access import AuthService, RoleService
from order_manager.domain import LineRequest, ValidationError


class AccessTests(unittest.TestCase):
    def setUp(self):
        self.db=connect(':memory:');self.auth=AuthService(self.db);self.auth.seed_demo()
        self.core=OrderService(self.db)
        self.tokens={r:self.auth.login(r,'Demo2026!') for r in ['admin','manager','catalog','analyst','customer']}
        self.s={r:RoleService(self.auth,t) for r,t in self.tokens.items()}
        self.line=LineRequest(self.core.rows('products',True)[0]['id'],'2')

    def tearDown(self):self.db.close()

    def shown_quote(self, rid):
        return json.loads(self.s['customer'].request(rid)['quote_json'])

    def test_registration_atomic_unique_and_hash(self):
        data=dict(login='newcustomer',password='Password123',name='ООО Новое',address='Мира, 1',phone='1234567',contact='Пётр')
        self.auth.register(**data)
        count=len(self.core.rows('customers'))
        with self.assertRaises(ValidationError):self.auth.register(**data)
        self.assertEqual(count,len(self.core.rows('customers')))
        user=self.db.execute('SELECT * FROM users WHERE login=?',('newcustomer',)).fetchone()
        self.assertNotEqual(user['password_hash'],'Password123')
        self.assertEqual(user['role'],'customer')
        token=self.auth.login('NEWCUSTOMER','Password123')
        self.assertEqual(RoleService(self.auth,token).search_orders(),[])

    def test_roles_and_ownership(self):
        for role in ('customer','manager','admin','analyst'):
            with self.assertRaises(ValidationError):self.s[role].save_product('x','','шт',False,'1',False)
        with self.assertRaises(ValidationError):self.s['catalog'].search_orders()
        with self.assertRaises(ValidationError):self.s['analyst'].rows('customers')
        with self.assertRaises(ValidationError):self.s['customer'].create_order(1,'2026-11-21',[self.line])
        other=self.core.save_customer('Другой','Адрес','1234567','Иван')
        oid=self.core.create_order(other,'2026-11-21',[self.line])
        with self.assertRaises(ValidationError):self.s['customer'].order(oid)
        with self.assertRaises(ValidationError):self.s['customer'].save_customer('x','x','1234567','x',record_id=other)

    def test_access_changes_invalidate_sessions_and_last_admin(self):
        user=self.s['customer'].user()
        self.auth.update_access(self.tokens['admin'],user['id'],'customer',False)
        with self.assertRaises(ValidationError):self.s['customer'].rows('products')
        with self.assertRaises(ValidationError):self.auth.login('customer','Demo2026!')
        admin=self.auth.user(self.tokens['admin'])
        with self.assertRaises(ValidationError):self.auth.update_access(self.tokens['admin'],admin['id'],'manager',True)
        with self.assertRaises(ValidationError):self.auth.update_access(self.tokens['admin'],admin['id'],'admin',False)

    def test_request_full_cycle_no_duplicate(self):
        customer=self.s['customer'];manager=self.s['manager']
        rid=customer.submit_request('2026-11-21',[self.line])
        before=len(self.core.search_orders())
        with self.assertRaises(ValidationError):customer.confirm_request(rid, self.shown_quote(rid))
        manager.agree_request(rid,[self.line])
        shown = self.shown_quote(rid)
        oid=customer.confirm_request(rid, shown)
        self.assertEqual(customer.request(rid)['status'],'Завершена')
        self.assertEqual(customer.order(oid)['customer_id'],customer.user()['customer_id'])
        self.assertEqual(len(self.core.search_orders()),before+1)
        with self.assertRaises(ValidationError):customer.confirm_request(rid, shown)
        with self.assertRaises(ValidationError):manager.reject_request(rid)

    def test_request_ownership_changed_quote_and_rollback(self):
        rid=self.s['customer'].submit_request('2026-11-21',[self.line]);self.s['manager'].agree_request(rid,[self.line])
        self.auth.register('another','Password123','Другая','Мира, 1','1234567','Анна')
        other=RoleService(self.auth,self.auth.login('another','Password123'))
        with self.assertRaises(ValidationError):other.confirm_request(rid, self.shown_quote(rid))
        before=len(self.core.search_orders())
        self.db.execute('UPDATE products SET price_cents=price_cents+1 WHERE id=?',(self.line.product_id,));self.db.commit()
        with self.assertRaises(ValidationError):self.s['customer'].confirm_request(rid, self.shown_quote(rid))
        self.assertEqual(len(self.core.search_orders()),before)
        self.s['manager'].agree_request(rid,[self.line])
        self.db.execute("CREATE TRIGGER fail_request BEFORE UPDATE ON requests WHEN NEW.status='Завершена' BEGIN SELECT RAISE(ABORT,'test'); END")
        self.db.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            self.s['customer'].confirm_request(rid, self.shown_quote(rid))
        self.assertEqual(len(self.core.search_orders()),before)
        self.assertEqual(self.s['customer'].request(rid)['status'],'Согласована')

    def test_reagreed_request_requires_new_confirmation(self):
        customer, manager = self.s['customer'], self.s['manager']
        rid = customer.submit_request('2026-11-21', [self.line])
        manager.agree_request(rid, [self.line])
        shown = self.shown_quote(rid)
        before = len(self.core.search_orders())
        revised = LineRequest(self.line.product_id, '3')
        manager.agree_request(rid, [revised])

        with self.assertRaisesRegex(ValidationError, 'Менеджер изменил условия'):
            customer.confirm_request(rid, shown)
        self.assertEqual(len(self.core.search_orders()), before)
        self.assertEqual(customer.request(rid)['status'], 'Согласована')
        self.assertIsNone(customer.request(rid)['order_id'])

        oid = customer.confirm_request(rid, self.shown_quote(rid))
        self.assertEqual(customer.order(oid)['lines'][0]['quantity'], '3')
        self.assertEqual(customer.request(rid)['order_id'], oid)
        self.assertEqual(len(self.core.search_orders()), before + 1)

    def test_bootstrap_once_and_logout(self):
        with self.assertRaises(ValidationError):self.auth.bootstrap('admin2','Password123','Администратор')
        self.auth.logout(self.tokens['manager'])
        with self.assertRaises(ValidationError):self.s['manager'].search_orders()
        with self.assertRaises(ValidationError):self.auth.users(self.tokens['customer'])


if __name__=='__main__':unittest.main()
