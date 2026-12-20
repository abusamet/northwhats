import unittest, sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__),'..','src'))
from datetime import datetime, timezone
from northwhats.core import *
from northwhats.core import (Contact, ContactList, Template, TemplateManager, Campaign,
 WhatsAppCloudClient, WhatsAppNumber, NumberRegistry, Agent, Conversation, SequenceStep)

class TestNorthWhats(unittest.TestCase):
    def test_normalize_bd(self):
        self.assertEqual(normalize_phone('01712345678'),'8801712345678')
    def test_normalize_plus(self):
        self.assertEqual(normalize_phone('+880 1712-345678'),'8801712345678')
    def test_normalize_00(self):
        self.assertEqual(normalize_phone('008801712345678'),'8801712345678')
    def test_valid_phone(self):
        self.assertTrue(is_valid_phone('01712345678'))
    def test_invalid_phone(self):
        self.assertFalse(is_valid_phone('123'))
    def test_mask(self):
        self.assertIn('*', mask_phone('01712345678'))
    def test_mask_ends(self):
        self.assertTrue(mask_phone('01712345678').endswith('678'))
    def test_contact_norm(self):
        self.assertEqual(Contact('01712345678').phone,'8801712345678')
    def test_within24_true(self):
        self.assertTrue(Contact('01712345678',last_inbound_at=datetime.now(timezone.utc).isoformat()).within_24h())
    def test_within24_false(self):
        self.assertFalse(Contact('01712345678').within_24h())
    def test_list_eligible(self):
        cl=ContactList()
        cl.add(Contact('01712345678',opt_in=True))
        cl.add(Contact('01812345678'))
        self.assertEqual(len(cl.eligible()),1)
    def test_list_optout(self):
        cl=ContactList()
        cl.add(Contact('01712345678',opt_in=True))
        cl.opt_out('01712345678')
        self.assertEqual(len(cl.eligible()),0)
    def test_list_optin(self):
        cl=ContactList()
        cl.add(Contact('01712345678'))
        cl.opt_in('01712345678')
        self.assertEqual(len(cl.eligible()),1)
    def test_list_tag(self):
        cl=ContactList()
        cl.add(Contact('01712345678',opt_in=True,tags=['vip']))
        self.assertEqual(len(cl.eligible('vip')),1)
        self.assertEqual(len(cl.eligible('x')),0)
    def test_csv_export(self):
        self.assertIn('phone', contacts_to_csv([Contact('01712345678',opt_in=True)]))
    def test_csv_import(self):
        self.assertEqual(len(contacts_from_csv('phone,name,opt_in\n01712345678,Rahim,true')),1)
    def test_csv_import_bad(self):
        self.assertEqual(len(contacts_from_csv('phone\n123')),0)
    def test_csv_roundtrip(self):
        cs=contacts_from_csv(contacts_to_csv([Contact('01712345678',name='R',opt_in=True)]))
        self.assertTrue(cs[0].opt_in)
    def test_tpl_vars(self):
        self.assertEqual(Template('t','Hi {{1}} {{2}}').variables,['1','2'])
    def test_tpl_render_list(self):
        self.assertEqual(Template('t','Hi {{1}}').render(['Rahim']),'Hi Rahim')
    def test_tpl_render_dict(self):
        self.assertEqual(Template('t','Hi {{1}}').render({'1':'R'}),'Hi R')
    def test_tpl_submit(self):
        self.assertEqual(Template('t','x').submit().status,'pending')
    def test_tpl_approve(self):
        self.assertTrue(Template('t','x').approve().sendable)
    def test_tpl_reject(self):
        self.assertFalse(Template('t','x').reject().sendable)
    def test_tpl_bad_cat(self):
        self.assertRaises(ValueError, Template('t','x',category='spam').submit)
    def test_tpl_manager(self):
        m=TemplateManager()
        m.add(Template('t','x',status='approved'))
        self.assertEqual(len(m.approved()),1)
    def test_personalise_name(self):
        self.assertEqual(personalise('Hi {name}',Contact('01712345678',name='Rahim')),'Hi Rahim')
    def test_personalise_var(self):
        self.assertEqual(personalise('{city}',Contact('01712345678',variables={'city':'Dhaka'})),'Dhaka')
    def test_personalise_masked(self):
        self.assertIn('*',personalise('{phone_masked}',Contact('01712345678')))
    def test_campaign_plan(self):
        cl=ContactList()
        cl.add(Contact('01712345678',name='R',opt_in=True))
        p=Campaign('c',Template('t','Hi {{1}}',status='approved')).plan(cl)
        self.assertEqual(p['eligible'],1)
    def test_campaign_skips_optout(self):
        cl=ContactList()
        cl.add(Contact('01712345678'))
        p=Campaign('c',Template('t','Hi',status='approved')).plan(cl)
        self.assertEqual(p['skipped_not_opted_in_or_tag'],1)
    def test_campaign_rate(self):
        cl=ContactList()
        [cl.add(Contact(f'0171234567{i}',opt_in=True)) for i in range(3)]
        p=Campaign('c',Template('t','Hi',status='approved'),rate_per_minute=1).plan(cl)
        self.assertEqual(len(p['batches']),3)
    def test_campaign_unapproved(self):
        self.assertRaises(ValueError, Campaign('c',Template('t','Hi')).plan, ContactList())
    def test_report_rates(self):
        r=campaign_report(100,90,45,9)
        self.assertEqual(r['delivery_rate'],90.0)
        self.assertEqual(r['read_rate'],50.0)
    def test_report_zero(self):
        self.assertEqual(campaign_report(0,0,0,0)['delivery_rate'],0.0)
    def test_client_dry(self):
        self.assertTrue(WhatsAppCloudClient().send({})['dry_run'])
    def test_client_payload(self):
        p=WhatsAppCloudClient().build_template_payload(Contact('01712345678',name='R',opt_in=True),Template('t','Hi {{1}}',status='approved'))
        self.assertEqual(p['type'],'template')
    def test_client_no_optin(self):
        self.assertRaises(PermissionError, WhatsAppCloudClient().build_template_payload, Contact('01712345678'), Template('t','Hi',status='approved'))
    def test_client_text_window(self):
        c=Contact('01712345678',opt_in=True,last_inbound_at=datetime.now(timezone.utc).isoformat())
        self.assertEqual(WhatsAppCloudClient().build_text_payload(c,'hi')['type'],'text')
    def test_client_text_blocked(self):
        self.assertRaises(PermissionError, WhatsAppCloudClient().build_text_payload, Contact('01712345678',opt_in=True), 'hi')
    def test_client_transport(self):
        cl=WhatsAppCloudClient('123','tok',dry_run=False,transport=lambda u,p,h:{'ok':True,'url':u})
        self.assertTrue(cl.send({})['ok'])
    def test_number_registry(self):
        r=NumberRegistry()
        r.add(WhatsAppNumber('01712345678',coexistence=True))
        self.assertEqual(len(r.healthy()),1)
    def test_agent_can(self):
        self.assertTrue(Agent('A','admin').can('manage'))
        self.assertFalse(Agent('B','viewer').can('reply'))
    def test_agent_available(self):
        self.assertFalse(Agent('A',open_chats=10).available)
    def test_intent_price(self):
        self.assertEqual(detect_intent('dam koto?'),'price')
    def test_intent_bn_price(self):
        self.assertEqual(detect_intent('দাম কত'),'price')
    def test_intent_order(self):
        self.assertEqual(detect_intent('order korte chai'),'order')
    def test_intent_delivery(self):
        self.assertEqual(detect_intent('delivery kobe'),'delivery')
    def test_intent_greeting(self):
        self.assertEqual(detect_intent('assalamu alaikum'),'greeting')
    def test_intent_optout(self):
        self.assertEqual(detect_intent('stop'),'opt_out')
    def test_intent_general(self):
        self.assertEqual(detect_intent('xyz'),'general')
    def test_lang_bn(self):
        self.assertEqual(detect_language('দাম কত'),'bn')
    def test_lang_banglish(self):
        self.assertEqual(detect_language('dam koto'),'bn')
    def test_lang_en(self):
        self.assertEqual(detect_language('hello there'),'en')
    def test_route(self):
        a=[Agent('Sadia','manager',['bn'],['price']),Agent('Tanvir','agent',['en'],[])]
        c=Conversation('1').add('c','dam koto')
        self.assertEqual(smart_route(c,a),'Sadia')
    def test_route_none(self):
        self.assertEqual(smart_route(Conversation('1'),[]),'')
    def test_monitoring(self):
        m=manager_monitoring([Conversation('1')], [Agent('A')])
        self.assertEqual(m['unassigned'],1)
    def test_auto_reply_price(self):
        r=auto_reply('dam koto',Contact('01712345678',name='R',opt_in=True))
        self.assertEqual(r['intent'],'price')
        self.assertIn('R',r['reply'])
    def test_auto_reply_optout(self):
        c=Contact('01712345678',opt_in=True)
        auto_reply('stop',c)
        self.assertFalse(c.opt_in)
    def test_auto_reply_human(self):
        self.assertTrue(auto_reply('refund chai kharap',Contact('01712345678'))['needs_human'])
    def test_translate_hint(self):
        self.assertTrue(translate_hint('দাম')['needs_translation'])
    def test_flow_valid(self):
        f=build_flow('x',[{'id':'s','type':'start','next':'e'},{'id':'e','type':'end'}])
        self.assertEqual(validate_flow(f),[])
    def test_flow_no_start(self):
        self.assertIn('no start node', validate_flow(build_flow('x',[{'id':'e','type':'end'}])))
    def test_flow_bad_next(self):
        self.assertTrue(validate_flow(build_flow('x',[{'id':'s','type':'start','next':'zzz'}])))
    def test_flow_run(self):
        f=build_flow('x',[{'id':'s','type':'start','text':'hi','next':'q'},{'id':'q','type':'question','text':'name?','options':['a'],'save_as':'name','next':'e'},{'id':'e','type':'end'}])
        r=run_flow(f,{'q':'Rahim'})
        self.assertEqual(r['collected']['name'],'Rahim')
    def test_flow_condition(self):
        f=build_flow('x',[{'id':'s','type':'start','next':'q'},{'id':'q','type':'question','options':['y'],'save_as':'ok','next':'c'},{'id':'c','type':'condition','field':'ok','equals':'y','then':'e','else':'e'},{'id':'e','type':'end','text':'done'}])
        self.assertIn('done',run_flow(f,{'q':'y'})['transcript'])
    def test_sequence(self):
        s=sequence_schedule([SequenceStep(1,'a'),SequenceStep(23,'b')])
        self.assertEqual(len(s),2)
    def test_click_link(self):
        self.assertTrue(click_to_whatsapp('01712345678','hi there').startswith('https://wa.me/8801712345678?text='))
    def test_widget(self):
        self.assertIn('wa.me', chat_widget_html('01712345678'))
    def test_webhook_zapier(self):
        self.assertEqual(webhook_payload('x',{},'zapier')['target'],'zapier')
    def test_webhook_parse(self):
        p={'entry':[{'changes':[{'value':{'messages':[{'from':'1','type':'text','text':{'body':'hi'}}]}}]}]}
        self.assertEqual(parse_inbound_webhook(p)[0]['text'],'hi')
    def test_order_shopify(self):
        self.assertEqual(order_event_template('shopify',{'order_id':'9','phone':'01712345678'})['variables']['2'],'9')
    def test_order_bad(self):
        self.assertRaises(ValueError, order_event_template, 'x', {})
    def test_dashboard(self):
        self.assertIn('NorthWhats', dashboard_html({'sent':10}))
    def test_demo(self):
        d=demo()
        self.assertEqual(d['eligible'],2)
        self.assertEqual(d['intent'],'price')

if __name__ == '__main__':
    unittest.main()

class TestUsersAndUI(unittest.TestCase):
    def test_register_login(self):
        s = UserStore(); s.register("a@example.com", "A", "password123", "admin")
        self.assertIsNotNone(s.login("a@example.com", "password123"))
    def test_login_wrong(self):
        s = UserStore(); s.register("a@example.com", "A", "password123")
        self.assertIsNone(s.login("a@example.com", "wrong-password"))
    def test_password_hashed(self):
        s = UserStore(); u = s.register("a@example.com", "A", "password123")
        self.assertNotIn("password123", u.password_hash)
    def test_short_password(self):
        self.assertRaises(ValueError, UserStore().register, "a@example.com", "A", "short")
    def test_duplicate(self):
        s = UserStore(); s.register("a@example.com", "A", "password123")
        self.assertRaises(ValueError, s.register, "a@example.com", "A", "password123")
    def test_bad_role(self):
        self.assertRaises(ValueError, UserStore().register, "a@example.com", "A", "password123", "root")
    def test_permissions(self):
        s = UserStore(); admin = s.register("a@example.com", "A", "password123", "admin")
        agent = s.register("b@example.com", "B", "password123", "agent")
        self.assertTrue(admin.can("manage")); self.assertFalse(agent.can("manage"))
    def test_set_role(self):
        s = UserStore(); admin = s.register("a@example.com", "A", "password123", "admin")
        s.register("b@example.com", "B", "password123", "agent")
        self.assertTrue(s.set_role(admin, "b@example.com", "manager"))
    def test_agent_cannot_set_role(self):
        s = UserStore(); agent = s.register("b@example.com", "B", "password123", "agent")
        self.assertFalse(s.set_role(agent, "b@example.com", "admin"))
    def test_deactivate_blocks_login(self):
        s = UserStore(); admin = s.register("a@example.com", "A", "password123", "admin")
        s.register("b@example.com", "B", "password123")
        s.deactivate(admin, "b@example.com")
        self.assertIsNone(s.login("b@example.com", "password123"))
    def test_team_public_no_hash(self):
        s = UserStore(); s.register("a@example.com", "A", "password123")
        self.assertNotIn("password_hash", s.team()[0])
    def test_dashboard_sections(self):
        h = demo_dashboard()
        for word in ("Shared Inbox", "Campaigns", "Chatbot Builder", "Contacts", "Team", "viewport"):
            self.assertIn(word, h)
    def test_dashboard_masked(self):
        self.assertNotIn("8801712345678", demo_dashboard())
