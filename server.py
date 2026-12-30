"""Local HTTP API and browser demonstration. No external service is required."""
from __future__ import annotations
import argparse
from functools import lru_cache
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs,urlsplit
from lab_common import ROOT,read_json
from IntentSearch.model import SearchIndex


class Application:
    def __init__(self, search=None):
        folder = Path(search or ROOT/'IntentSearch/outputs/demo')
        self.index = SearchIndex.load(folder/'model')
        self.reports = {'search': read_json(folder/'metrics.json')}

    @lru_cache(maxsize=256)
    def searches(self,query,k,method,budget,max_price):
        return dict(self.index.search(query,k,method,budget,max_price),data_kind=self.index.metadata['data_kind'])

    def route(self,url):
        parsed=urlsplit(url);params=parse_qs(parsed.query,max_num_fields=20)
        def get(name,default):return params.get(name,[default])[0]
        if parsed.path=='/api/health':
            return {'status': 'ok', 'models': ['IntentSearch'],
                    'data_kind': self.index.metadata['data_kind']}
        if parsed.path == '/api/reports':
            return self.reports
        if parsed.path == '/api/catalog':
            return {'products': len(self.index.products)}
        if parsed.path=='/api/search':
            k=int(get('k','10'));budget=int(get('budget',str(self.index.metadata['budget'])))
            if not 1<=k<=50 or not k<=budget<=500:raise ValueError('Require 1<=k<=50 and k<=budget<=500')
            max_price=get('max_price',None)
            return self.searches(get('q',''),k,get('method','rerank'),budget,float(max_price) if max_price is not None else None)
        raise KeyError('Unknown endpoint')


def handler_class(app):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            try:
                if len(self.path)>8192:raise ValueError('URL too long')
                if urlsplit(self.path).path=='/':
                    payload=(ROOT/'web/index.html').read_bytes();status=200;kind='text/html; charset=utf-8'
                else:
                    payload=json.dumps(app.route(self.path),allow_nan=False).encode();status=200;kind='application/json'
            except (ValueError,TypeError) as error:
                payload=json.dumps({'error':str(error)}).encode();status=400;kind='application/json'
            except KeyError:
                payload=b'{"error":"Not found"}';status=404;kind='application/json'
            except Exception:
                payload=b'{"error":"Internal request failure"}';status=500;kind='application/json'
            self.send_response(status)
            self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(payload)))
            self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store')
            self.end_headers();self.wfile.write(payload)
        def log_message(self,format,*args):pass
    return Handler


def make_server(app,host='127.0.0.1',port=8765):
    return ThreadingHTTPServer((host,port),handler_class(app))


def main():
    parser=argparse.ArgumentParser(description='Serve a local IntentSearch index')
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--search',type=Path)
    args=parser.parse_args()
    try:app=Application(args.search)
    except FileNotFoundError:parser.exit(2,'Models missing. Run ./run.sh demo first, or supply complete output directories.\n')
    server=make_server(app,port=args.port)
    print(f'IntentSearch is running at http://127.0.0.1:{server.server_port}',flush=True)
    print('Data provenance is shown in the UI and each API response. Ctrl-C to stop.',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()


if __name__=='__main__':main()
