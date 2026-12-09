# 쇼츠오토 첫 커밋: 내 비공개 저장소(joonho-lee-free/short_auto)로 올리기
Set-Location C:\short_auto
Write-Host "1) 연결 주소를 내 저장소로 바꿉니다"
git remote remove origin 2>$null
git remote add origin https://github.com/joonho-lee-free/short_auto.git
git remote -v

Write-Host "2) 올릴 파일을 모읍니다"
git add -A

Write-Host "3) 인증키 파일이 섞였는지 확인합니다"
$bad = git -c core.quotepath=false ls-files | Where-Object { ($_ -match 'key|\.env|키관리') -and ($_ -ne '.env.example') }
if ($bad) {
  Write-Host ""
  Write-Host "!! 멈춤: 아래 파일이 올라갈 뻔했습니다. 이 목록을 Claude에게 보여 주세요." -ForegroundColor Red
  $bad | ForEach-Object { Write-Host "   $_" }
  git reset -q
  exit 1
}
Write-Host "   정상 (키 파일 없음)" -ForegroundColor Green

if (-not (git config user.email)) {
  git config user.name "joonho-lee-free"
  git config user.email "joonho-lee-free@users.noreply.github.com"
}

Write-Host "4) 커밋합니다"
git commit -q -m "Server PC migration baseline (2026-12-09)"
git log --oneline -1

Write-Host "5) GitHub에 올립니다 (로그인 창이 뜨면 joonho-lee-free 로 로그인)"
git push -u origin main
if ($LASTEXITCODE -eq 0) { Write-Host "완료: https://github.com/joonho-lee-free/short_auto" -ForegroundColor Green }
else { Write-Host "!! 올리기 실패: 위 메시지를 Claude에게 보여 주세요." -ForegroundColor Red }
