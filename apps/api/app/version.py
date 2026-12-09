"""웹 화면이 기대하는 API 버전.

백엔드 기능이 바뀔 때마다 올립니다. 웹(apps/web/src/apiVersion.ts)의 REQUIRED_API_VERSION 보다
낮으면 화면 위에 "API 서버를 재시작하세요" 안내가 뜹니다 (서버가 예전 코드로 돌고 있다는 뜻).
"""

API_VERSION = 15
