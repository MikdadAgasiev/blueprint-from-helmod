from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import engine

class SearchTests(unittest.TestCase):
    def setUp(self):
        self.opts={'link_mode':'direct','layout_search':'normal'}
        self.data={'job':{'settings':self.opts,'recipes':[{'factory':{'count':3}}]}}
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'job.json'

    @patch.object(engine,'thread_limit',return_value=1)
    def test_bounded(self,_):
        self.data['job']['recipes'][0]['factory']['count']=300
        self.opts.update(distribution_mode='containers',max_width=330)
        for h,expected in [(0,'ports'),(213,'bounded')]:
            self.opts.update(max_height=h)
            with patch.object(engine,'_plan',return_value=((0,1,1,1),'ok',1)) as plan:
                self.assertEqual(engine.compute(self.path,None,self.data),1)
                self.assertEqual(plan.call_args_list[0].args[-1],expected)

    @patch.object(engine,'thread_limit',return_value=1)
    def test_square_envelope_fallback(self,_):
        self.data['job']['recipes'][0]['factory']['count']=300
        self.opts.update(distribution_mode='containers',max_width=330,max_height=312,layout_shape='auto')
        with patch.object(engine,'_plan',side_effect=[ValueError(),((0,1,1,1),'ok',1)]) as plan:
            self.assertEqual(engine.compute(self.path,None,self.data),1)
            self.assertEqual([x.args[-1] for x in plan.call_args_list],['bounded-wide','bounded'])

    @patch.object(engine,'thread_limit',return_value=1)
    def test_adaptive_routing(self,_):
        self.data['job']['recipes']*=30
        self.data['job']['recipes'][0]['factory']['count']=10
        self.opts.update(distribution_mode='containers',max_width=330,max_height=213,
                         layout_shape='auto',transfer_mode='auto_equipment')
        seen=[]

        def try_route(*args,repair):
            seen.append(tuple(map(set,repair)))
            if len(seen)==4:
                return ((0,1,1,1),'ok',1)
            error=ValueError('incomplete')
            error.missing={str(len(seen))}
            raise error
        with patch.object(engine,'_plan',side_effect=try_route):
            self.assertEqual(engine.compute(self.path,None,self.data),1)
        self.assertEqual(seen[-1],({'1'},{'2','3'}))

    @patch.object(engine,'thread_limit',return_value=1)
    def test_large_perimeter(self,_):
        self.data['job']['recipes']*=12
        ok=((0,1,1,1),'ok',1)
        for results in ([ok],[ValueError('broken'),ok]):
            with patch.object(engine,'_plan',side_effect=results) as plan:
                self.assertEqual(engine.compute(self.path,None,self.data),1)
                self.assertEqual(plan.call_count,len(results))
                self.assertEqual(plan.call_args_list[0].args[-1],'edge')
                if len(results)>1:self.assertEqual(plan.call_args.args[-1],99)

    @patch.object(engine,'thread_limit',return_value=1)
    def test_group_fallback(self,_):
        self.data['job']['recipes']*=12
        self.opts['distribution_mode']='containers'
        with patch.object(engine,'_plan',side_effect=[ValueError('broken'),((0,1,1,1),'ok',1)]) as plan:
            self.assertEqual(engine.compute(self.path,None,self.data),1)
            self.assertEqual([x.args[-1] for x in plan.call_args_list],['group3','group2'])

    @patch.object(engine,'thread_limit',return_value=1)
    def test_all_groups_fail(self,_):
        self.data['job']['recipes']*=12
        self.opts['distribution_mode']='containers'
        with patch.object(engine,'_plan',side_effect=[ValueError('broken')]*3+[((0,1,1,1),'ok',1)]) as plan:
            self.assertEqual(engine.compute(self.path,None,self.data),1)
            self.assertEqual([x.args[-1] for x in plan.call_args_list],['group3','group2','group','edge'])

    @patch.object(engine,'thread_limit',return_value=1)
    def test_skip_identical_groups(self,_):
        self.data['job']['recipes']*=12
        self.opts['distribution_mode']='containers'
        error=ValueError('broken')
        error.moved_groups=1
        with patch.object(engine,'_plan',side_effect=[error,((0,1,1,1),'ok',1)]) as plan:
            self.assertEqual(engine.compute(self.path,None,self.data),1)
            self.assertEqual([x.args[-1] for x in plan.call_args_list],['group3','edge'])

    def test_limit(self):
        with patch.object(engine.os,'cpu_count',return_value=8),patch.object(engine,'free_mb',return_value=4096):
            self.opts['worker_threads']=16
            self.assertEqual(engine.thread_limit(self.opts,True),2)
            self.opts['link_mode']='independent'
            self.assertEqual(engine.thread_limit(self.opts,False),1)

    @patch.object(engine,'thread_limit',return_value=4)
    def test_selection(self,_):
        def plan(data,progress,mode,first,stride,last):
            if first==1:raise ValueError('incomplete layout')
            return ((0,100 if first!=2 else 120,20,first),'log',first)
        with patch.object(engine,'_plan',side_effect=plan):
            self.assertEqual(engine.compute(self.path,None,self.data),3)

    @patch.object(engine,'thread_limit',return_value=2)
    def test_large_auto(self,_):
        self.data['job']['recipes'][0]['factory']['count']=300
        with patch.object(engine,'_plan',return_value=((0,1,1,1),'log',1)) as plan:
            self.assertEqual(engine.compute(self.path,None,self.data),1)
            self.assertEqual(plan.call_count,1)
        with patch.object(engine,'_plan',side_effect=[ValueError(),((0,2,1,2),'',2),((0,3,1,3),'',3)]) as plan:
            self.assertEqual(engine.compute(self.path,None,self.data),2)
            self.assertEqual(plan.call_count,3)

    @patch.object(engine,'thread_limit',return_value=1)
    def test_packed_fallback(self,_):
        self.data['job']['recipes']*=2
        original=((0,100,10,2),'ok','original')
        tighter=((0,90,9,2),'ok','packed')
        for challenger,expected in [(ValueError('broken'),'original'),(tighter,'packed')]:
            with patch.object(engine,'_plan',side_effect=[original,challenger,ValueError()]):
                self.assertEqual(engine.compute(self.path,None,self.data),expected)

    def test_large_container_ports(self):
        self.opts['distribution_mode']='containers'
        self.data['job']['recipes'][0]['factory']['count']=300
        ok=((0,1,1,1),'ok',1)
        for results in ([ok],[ValueError('incomplete layout'),ok]):
            with patch.object(engine,'_plan',side_effect=results) as plan:
                self.assertEqual(engine.compute(self.path,None,self.data),1)
                self.assertEqual(plan.call_args_list[0].args[-1],'ports')
                self.assertEqual(plan.call_count,len(results))

if __name__=='__main__':unittest.main()
