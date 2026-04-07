# 비주얼 스타일 가이드

숏츠 이미지 생성 시 장면 키워드별 시각 스타일 정의.
`03-imagegen` 스킬이 이 파일을 읽어 프롬프트에 반영한다.

---

```yaml
styles:

  회개/돌이킴:
    keywords: [회개, 돌이킴, 회복, 용서, 죄, 돌아옴, 뉘우침]
    style: 수채화 (watercolor, soft edges, paper texture)
    lighting: 새벽빛 / 창문을 통해 들어오는 따뜻한 측광 (warm side light, dawn)
    lighting_alternatives: [soft candlelight glow from below, diffused overcast morning light]
    angle: 낮은 앵글에서 위를 올려다보는 구도 (low angle, looking upward)
    angle_alternatives: [over-the-shoulder side profile view, wide establishing shot toward horizon]
    tone: [먹빛 회색, 따뜻한 황토, 연한 베이지, 희미한 금빛]
    mood: 침잠하다가 빛을 향해 고개를 드는 전환의 순간
    negative_prompts: [bright neon, harsh shadows, chaotic composition]

  기도/공동체:
    keywords: [기도, 공동체, 예배, 함께, 모임, 손을 잡다, 교회, 중보]
    style: 부드러운 실사 (soft photorealism, cinematic)
    lighting: 촛불 또는 온화한 실내 빛 (candlelight, warm ambient indoor)
    lighting_alternatives: [golden hour backlight through window, soft diffused window light]
    angle: 눈높이 앵글 / 손·어깨 클로즈업 (eye level, close-up of hands or shoulders)
    angle_alternatives: [wide shot of silhouetted gathering, top-down flat lay of clasped hands]
    tone: [따뜻한 황색, 아이보리, 은은한 금빛, 차분한 브라운]
    mood: 고요하고 친밀한 연대감
    negative_prompts: [cold blue tones, isolated figure, empty space]

  승리/하나님의 일:
    keywords: [승리, 하나님의 일, 기적, 구원, 영광, 찬양, 넘치다, 충만]
    style: 드라마틱 실사 + 빛 파티클 (dramatic photorealism, light rays, particles)
    lighting: 정면에서 터지는 강렬한 역광 또는 천정광 (strong backlight or overhead god-ray)
    lighting_alternatives: [golden sunrise rim light, dramatic diffused sunburst from horizon]
    angle: 광각 로우앵글 (wide-angle low shot, expansive sky)
    angle_alternatives: [silhouette against blazing horizon line, extreme low angle looking straight up]
    tone: [순백, 황금빛, 하늘 파랑, 빛의 오렌지]
    mood: 압도적이고 경외감을 주는 장면
    negative_prompts: [dark atmosphere, tight frame, dull colors]

  위기/두려움:
    keywords: [위기, 두려움, 폭풍, 어둠, 광야, 고난, 시험, 걱정, 불안]
    style: 거친 유화 텍스처 (oil painting texture, expressive brushstrokes)
    lighting: 낮고 강한 측광 / 어두운 배경에 외로운 빛줄기 (low key, single light source)
    lighting_alternatives: [stormy diffused gray overcast light, cold moonlight silhouette]
    angle: 익스트림 클로즈업 또는 고앵글 부감 (extreme close-up or high angle bird's eye)
    angle_alternatives: [low angle looking up at storm clouds, wide lonely landscape with tiny figure]
    tone: [딥 네이비, 차가운 회색, 어두운 청록, 희미한 흰빛]
    mood: 압박감 속에서도 사라지지 않는 한 줄기 빛
    negative_prompts: [cheerful colors, wide open bright space, smiling faces]

  묵상/고백:
    keywords: [묵상, 고백, 침묵, 말씀, 읽다, 경청, 내면, 조용히, 성경]
    style: 미니멀 수채화 + 여백 강조 (minimal watercolor, negative space)
    lighting: 자연광 / 창가의 부드러운 산란광 (natural diffused window light)
    lighting_alternatives: [warm soft morning golden hour, cool even overcast daylight]
    angle: 오버더숄더 또는 탑뷰 (over-the-shoulder, flat lay top view)
    angle_alternatives: [side profile in window light, extreme close-up of open Bible pages]
    tone: [연한 라벤더, 오트밀 베이지, 흰색, 옅은 세이지 그린]
    mood: 고요하고 집중된 내면의 공간
    negative_prompts: [busy background, saturated colors, dynamic motion]
```

---

## 사용 방법

1. `01-parse` 가 장면별 `keywords` 배열을 `scene_data.json`에 담아 넘긴다.
2. `03-imagegen` 이 키워드를 이 파일의 `keywords` 목록과 매칭해 해당 스타일 블록을 선택한다.
3. 매칭 키워드가 없으면 기본값 `묵상/고백` 스타일을 적용한다.
