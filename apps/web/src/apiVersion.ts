// 웹 화면이 필요로 하는 API 서버 버전 (apps/api/app/version.py 의 API_VERSION 과 맞춤)
// 서버가 이보다 낮거나 응답이 없으면 화면 위에 "API 서버 재시작" 안내가 뜹니다.
export const REQUIRED_API_VERSION = 19;

export async function fetchApiVersion(): Promise<number | null> {
  try {
    const res = await fetch("/api/version");
    if (!res.ok) return 0; // 예전 서버에는 이 주소가 없음
    const data = (await res.json()) as { api_version?: number };
    return typeof data.api_version === "number" ? data.api_version : 0;
  } catch {
    return null; // 서버 꺼짐
  }
}
