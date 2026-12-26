"""Проверка ролевого GUI и снимки реальных окон в изолированной базе."""
import argparse
import ctypes
import sys
import time
import tkinter as tk
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from order_manager.database import connect
from order_manager.service import OrderService
from order_manager.portal import Portal,RequestEditor
from order_manager.gui import OrderEditor


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--screenshots',type=Path);args=parser.parse_args()
    if args.screenshots:args.screenshots.mkdir(parents=True,exist_ok=True)
    ctypes.windll.user32.SetProcessDPIAware()
    db=connect(':memory:');core=OrderService(db);root=tk.Tk();errors=[]
    try:
        portal=Portal(root,core,Path('data'),demo=True)
        root.geometry('1280x820+30+30')
        def update():
            root.update_idletasks();root.update()
            root.report_callback_exception=lambda *e:errors.append(e)
        def snap(name,window=None):
            update()
            if args.screenshots:
                from PIL import ImageGrab
                window=window or root;window.lift();window.update();time.sleep(.15)
                # Capture only our native window, even if another app covers it.
                hwnd=ctypes.windll.user32.GetParent(window.winfo_id())
                ImageGrab.grab(window=hwnd).save(args.screenshots/(name+'.png'))
        def login(role):
            if portal.token:portal.logout()
            portal.login_vars['login'].set(role);portal.login_vars['password'].set('Demo2026!')
            portal.login_submit();update();assert portal.auth.user(portal.token)['role']==role
        def tab(label):
            for t in portal.app.notebook.tabs():
                if portal.app.notebook.tab(t,'text')==label:portal.app.notebook.select(t);update();return
            raise AssertionError(label)

        snap('01-login')
        portal.login_vars['login'].set('customer');portal.login_vars['password'].set('wrong')
        portal.login_submit();update();assert portal.login_error.cget('text');snap('02-login-error')
        form=portal.registration()
        for k,v in dict(login='newclient',password='Password123',repeat='Password123',name='ООО «Вектор»',
                         address='Красноярск, ул. Ленина, 15',phone='+7 913 555-01-02',contact='Анна Смирнова').items():form.variables[k].set(v)
        snap('03-registration',form)
        with patch('order_manager.portal.messagebox.showinfo'):form.save()
        assert not form.winfo_exists()

        login('manager');snap('04-manager')
        assert [x.kind for x in portal.app.catalogs]==['customers']
        editor=OrderEditor(portal.app);update()
        editor.customer.set(next(iter(editor.customer_map)))
        editor.product.set(next(k for k,v in editor.products.items() if v['name']=='Бумага А4'));editor.product_changed()
        editor.method.set(next(iter(editor.delivery_map)));editor.method_changed();editor.count.set('5');editor.add_line()
        snap('05-order-editor',editor)
        with patch('order_manager.gui.messagebox.askyesno',return_value=True):editor.confirm()
        update()
        cards=[x for x in root.winfo_children() if isinstance(x,tk.Toplevel)]
        snap('06-order-card',cards[-1]);cards[-1].destroy()

        login('catalog');tab('Товары');snap('07-catalog')
        assert {x.kind for x in portal.app.catalogs}=={'products','delivery_methods','product_delivery'}
        form=portal.app.edit_record('product_delivery',core.rows('product_delivery')[0]['id']);snap('08-tariff',form);form.destroy()

        login('customer');tab('Каталог и доставка')
        # Exercise catalog selection and delivery display through real widgets.
        def trees(widget):
            out=[]
            from tkinter import ttk
            for c in widget.winfo_children():
                if isinstance(c,ttk.Treeview):out.append(c)
                out+=trees(c)
            return out
        ptab=root.nametowidget(portal.app.notebook.select())
        pt=trees(ptab)[0];pt.selection_set(str(next(r['id'] for r in core.rows('products') if r['name']=='Бумага А4')));update()
        from tkinter import ttk
        delivery_labels=[w for w in ptab.winfo_children() if isinstance(w,ttk.Label) and 'Самовывоз' in str(w.cget('text'))]
        assert delivery_labels and delivery_labels[0].winfo_ismapped(),'Доставка должна быть видна'
        snap('09-customer-catalog')
        tab('Мои реквизиты');snap('10-profile')
        tab('Заявки');editor=RequestEditor(portal.app);update()
        editor.product.set(next(k for k,v in editor.products.items() if v['name']=='Бумага А4'));editor.product_changed()
        editor.method.set(next(iter(editor.delivery_map)));editor.method_changed();editor.count.set('10');editor.add_line()
        snap('11-request-editor',editor);editor.confirm();update()
        rid=portal.service.requests()[0]['id'];assert portal.service.request(rid)['status']=='Новая'
        snap('12-customer-requests')

        login('manager');tab('Заявки');portal.request_tree.selection_set(str(rid));editor=portal.agree();update()
        snap('13-manager-agreement',editor);editor.confirm();update()
        assert portal.service.request(rid)['status']=='Согласована'
        login('customer');tab('Заявки');portal.request_tree.selection_set(str(rid));window=portal.request_details()
        snap('14-request-details',window);window.destroy()
        window=portal.confirm();snap('14a-confirmation',window)
        button=next(widget for widget in window.winfo_children()[0].winfo_children()
                    if isinstance(widget,ttk.Button) and widget['text']=='Подтвердить эти условия')
        button.invoke()
        update();assert portal.service.request(rid)['status']=='Завершена'
        for c in root.winfo_children():
            if isinstance(c,tk.Toplevel):c.destroy()
        tab('Мои заказы');snap('15-customer-orders')

        login('admin');tab('Пользователи');snap('16-users')
        form=portal.create_staff()
        for k,v in dict(login='manager2',password='Password123',full_name='Елена Соколова',role='Менеджер по продажам').items():form.variables[k].set(v)
        snap('17-create-staff',form);form.save();update()
        uid=next(x['id'] for x in portal.auth.users(portal.token) if x['login']=='manager2')
        portal.users_tree.selection_set(str(uid));form=portal.edit_access();form.variables['active'].set(False)
        snap('18-access',form);form.save();update()
        tab('Журнал действий');snap('19-audit');tab('Сводка');snap('20-summary')
        login('analyst');snap('21-analyst')
        assert portal.app is None
        portal.logout();update();assert not portal.token
        assert not errors,errors
        print('Portal GUI OK: registration, login, 5 roles, request agreement/confirmation, staff creation/block, logout')
    finally:root.destroy();db.close()


if __name__=='__main__':main()
