import unittest
from unittest.mock import patch
from discovery import discover,seconds,instagram_dataset

class TestDiscovery(unittest.TestCase):
    def test_length(self):
        self.assertEqual(seconds('PT3M'),180)
        self.assertEqual(seconds('PT1H'),0)
    def test_filter(self):
        ids=['a'*11,'b'*11,'c'*11]
        def fake(url,p,h):
            if url.endswith('/search'):
                return {'items':[{'id':{'videoId':v}} for v in ids]}
            return {'items':[dict(id=v,contentDetails={'duration':duration},status={'privacyStatus':status}) for v,duration,status in zip(ids,['PT1M','PT4M','PT55S'],['public','public','private'])]}
        result=discover(fetch=fake,key='fixture')
        self.assertEqual(len(result['rows']),1)
        self.assertIsNone(result['rows'][0]['metrics']['likeCount'])
    def test_error(self):
        def fail(*args):
            raise RuntimeError('denied')
        self.assertEqual(discover(fetch=fail,key='fixture')['errors'],['denied'])
    @patch('discovery.secret',return_value='fixture')
    def test_import(self,_):
        records=[{'url':'https://www.instagram.com/reel/abc/?igsh=x'},{'url':'https://instagram.com/reel/abc/'},{'url':'https://instagram.com/p/xyz/'}]
        self.assertEqual(len(instagram_dataset(fetch=lambda *args:records)),1)
