const en = {
  tagline: 'Finds the steps your instructions leave out, and asks you about them.',
  notReady: 'Setup build. Adding a manual or a video is not available yet.',
  status: 'Setup status',
  loading: 'Checking the server…',
  offline: 'Cannot reach the server. Start the backend, then try again.',
  retry: 'Try again',
  database: 'Database',
  ffmpeg: 'Video tool (ffmpeg)',
  key: 'Nebius API key',
  results: 'Detection results',
  ok: 'Ready',
  failed: 'Not working',
  keySet: 'Set, not tested',
  keyMissing: 'Not set',
  notMeasured: 'Not measured',
}

export type Language = 'en' | 'ko'

export const text: Record<Language, typeof en> = {
  en,
  ko: {
    tagline: '설명서에서 빠진 단계를 찾아 작성자에게 물어봅니다.',
    notReady: '준비 단계입니다. 설명서와 영상은 아직 등록할 수 없습니다.',
    status: '준비 상태',
    loading: '서버를 확인하는 중…',
    offline: '서버에 연결할 수 없습니다. 백엔드를 켠 뒤 다시 시도해 주세요.',
    retry: '다시 시도',
    database: '데이터베이스',
    ffmpeg: '영상 도구 (ffmpeg)',
    key: 'Nebius API 키',
    results: '누락 탐지 결과',
    ok: '준비됨',
    failed: '작동하지 않음',
    keySet: '설정됨, 호출 확인 전',
    keyMissing: '설정되지 않음',
    notMeasured: '미측정',
  },
}
