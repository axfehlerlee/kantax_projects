"""로컬 대시보드의 실행 진입점."""

from wsgiref.simple_server import make_server
from adapters.inbound.web.dashboard import app, identity, PreviewServer, PrivateRequestHandler

if __name__ == "__main__":
    with make_server("127.0.0.1", 8000, app, server_class=PreviewServer,
                     handler_class=PrivateRequestHandler) as server:
        print(f"브라우저에서 {identity.origin or 'http://127.0.0.1:8000'} 을 열어주세요.")
        server.serve_forever()
