// Mock of GET /api/grammar (?mock=1 only): a handful of the real cards from backend/content/grammar, copied as they are served.
// A related key whose card is missing here is simply not shown as a chip.
const CARDS = [
  {
    "key": "akkusativ",
    "title": {
      "vi": "Đối cách: den, die, das",
      "en": "Accusative: den, die, das"
    },
    "rule": {
      "vi": "Tân ngữ trực tiếp đứng ở Akkusativ, và chỉ giống đực đổi: der thành den, ein thành einen.",
      "en": "A direct object is in the accusative, and only the masculine changes: der becomes den, ein becomes einen."
    },
    "pattern": "Subjekt + Verb + den Mann / die Frau / das Kind",
    "examples": [
      {
        "de": "Der Mann sieht den Hund.",
        "vi": "Người đàn ông nhìn thấy con chó.",
        "en": "The man sees the dog."
      },
      {
        "de": "Er liest das Buch.",
        "vi": "Anh ấy đọc quyển sách.",
        "en": "He reads the book."
      },
      {
        "de": "Wir essen die Suppe.",
        "vi": "Chúng tôi ăn món súp.",
        "en": "We eat the soup."
      }
    ],
    "mistake": {
      "wrong": "Ich sehe der Hund.",
      "right": "Ich sehe den Hund.",
      "note": {
        "vi": "Hund là tân ngữ của sehen, nên der đổi thành den.",
        "en": "Hund is the object of sehen, so der becomes den."
      }
    },
    "compare_vi": {
      "vi": "Tiếng Việt giữ nguyên từ dù danh từ là chủ ngữ hay tân ngữ. Tiếng Đức đổi mạo từ: der Hund, den Hund.",
      "en": "Vietnamese uses the same word for subject and object. German changes the article: der Hund, den Hund."
    },
    "related": [
      "dativ",
      "pronomen"
    ]
  },
  {
    "key": "dativ",
    "title": {
      "vi": "Tặng cách: dem, der, den",
      "en": "Dative: dem, der, den"
    },
    "rule": {
      "vi": "Người nhận và các động từ như helfen, danken, gehören đi với Dativ: dem (der, das), der (die), den + -n (số nhiều).",
      "en": "The receiver and verbs like helfen, danken, gehören take the dative: dem (der, das), der (die), den + -n (plural)."
    },
    "pattern": "dem Kind · der Frau · den Kindern",
    "examples": [
      {
        "de": "Ich gebe dem Kind einen Apfel.",
        "vi": "Tôi đưa cho đứa trẻ một quả táo.",
        "en": "I give the child an apple."
      },
      {
        "de": "Wir danken dem Lehrer.",
        "vi": "Chúng tôi cảm ơn thầy giáo.",
        "en": "We thank the teacher."
      },
      {
        "de": "Ich helfe der Frau.",
        "vi": "Tôi giúp người phụ nữ.",
        "en": "I help the woman."
      }
    ],
    "mistake": {
      "wrong": "Ich helfe die Frau.",
      "right": "Ich helfe der Frau.",
      "note": {
        "vi": "helfen luôn đi với Dativ: die Frau đổi thành der Frau.",
        "en": "helfen always takes the dative: die Frau becomes der Frau."
      }
    },
    "compare_vi": {
      "vi": "Tiếng Việt nói 'đưa cho đứa trẻ' bằng giới từ 'cho'. Tiếng Đức đánh dấu người nhận bằng mạo từ: dem Kind.",
      "en": "Vietnamese marks the receiver with 'cho'. German marks it with the article: dem Kind."
    },
    "related": [
      "akkusativ",
      "pronomen",
      "wechselpraepositionen"
    ]
  },
  {
    "key": "wechselpraepositionen",
    "title": {
      "vi": "Giới từ hai cách: wo? hay wohin?",
      "en": "Two-way prepositions: wo? or wohin?"
    },
    "rule": {
      "vi": "in, an, auf, vor, hinter, neben, über, unter, zwischen: chỉ vị trí (wo?) dùng Dativ, chỉ hướng đi tới (wohin?) dùng Akkusativ.",
      "en": "in, an, auf, vor, hinter, neben, über, unter, zwischen: a place (wo?) takes the dative, a direction (wohin?) takes the accusative."
    },
    "pattern": "wo? → Dativ · wohin? → Akkusativ",
    "examples": [
      {
        "de": "Das Buch liegt auf dem Sofa.",
        "vi": "Quyển sách nằm trên ghế sofa.",
        "en": "The book is lying on the sofa."
      },
      {
        "de": "Ich lege das Buch auf das Sofa.",
        "vi": "Tôi đặt quyển sách lên ghế sofa.",
        "en": "I put the book on the sofa."
      },
      {
        "de": "Wir sind in der Schule.",
        "vi": "Chúng tôi đang ở trường.",
        "en": "We are at school."
      },
      {
        "de": "Wir gehen in die Schule.",
        "vi": "Chúng tôi đi đến trường.",
        "en": "We are going to school."
      }
    ],
    "mistake": {
      "wrong": "Ich lege das Buch auf dem Sofa.",
      "right": "Ich lege das Buch auf das Sofa.",
      "note": {
        "vi": "legen là đặt vào đâu (wohin?), nên dùng Akkusativ: auf das Sofa.",
        "en": "legen means putting something somewhere (wohin?), so use the accusative: auf das Sofa."
      }
    },
    "compare_vi": {
      "vi": "Tiếng Việt nói 'trên ghế' dù sách đang nằm hay được đặt lên. Tiếng Đức đổi mạo từ: dem Sofa, das Sofa.",
      "en": "Vietnamese says 'trên ghế' either way. German changes the article: dem Sofa (place), das Sofa (direction)."
    },
    "related": [
      "dativ",
      "akkusativ"
    ]
  },
  {
    "key": "v2",
    "title": {
      "vi": "Động từ luôn ở vị trí thứ hai",
      "en": "The verb always comes second"
    },
    "rule": {
      "vi": "Trong câu chính, động từ chia luôn ở vị trí thứ hai. Nếu câu mở đầu bằng heute, morgen... thì chủ ngữ đứng sau động từ.",
      "en": "In a main clause the conjugated verb is always second. If the sentence starts with heute, morgen..., the subject follows the verb."
    },
    "pattern": "Platz 1 + Verb + Subjekt + …",
    "examples": [
      {
        "de": "Ich fahre heute nach Berlin.",
        "alt": "Heute fahre ich nach Berlin.",
        "vi": "Hôm nay tôi đi Berlin.",
        "en": "Today I'm going to Berlin."
      },
      {
        "de": "Sie wohnt jetzt in der Stadt.",
        "alt": "Jetzt wohnt sie in der Stadt.",
        "vi": "Bây giờ cô ấy sống ở thành phố.",
        "en": "She lives in the city now."
      }
    ],
    "mistake": {
      "wrong": "Heute ich fahre nach Berlin.",
      "right": "Heute fahre ich nach Berlin.",
      "note": {
        "vi": "Sau heute, động từ fahre phải đứng ngay vị trí thứ hai, trước ich.",
        "en": "After heute the verb fahre must be in second place, before ich."
      }
    },
    "compare_vi": {
      "vi": "Tiếng Việt giữ nguyên trật tự: 'hôm nay tôi đi'. Tiếng Đức đảo chủ ngữ ra sau động từ: Heute fahre ich.",
      "en": "Vietnamese keeps the order: 'hôm nay tôi đi'. German moves the subject after the verb: Heute fahre ich."
    },
    "related": [
      "nebensaetze",
      "weil_dass",
      "modalverben"
    ]
  },
  {
    "key": "konjugation",
    "title": {
      "vi": "Chia động từ theo chủ ngữ",
      "en": "Verb endings by subject"
    },
    "rule": {
      "vi": "Động từ đổi đuôi theo chủ ngữ: ich -e, du -st, er/sie -t, wir -en, ihr -t, sie/Sie -en.",
      "en": "The verb ending follows the subject: ich -e, du -st, er/sie -t, wir -en, ihr -t, sie/Sie -en."
    },
    "pattern": "Stamm + -e / -st / -t / -en / -t / -en",
    "examples": [
      {
        "de": "Ich wohne in der Stadt.",
        "vi": "Tôi sống ở thành phố.",
        "en": "I live in the city."
      },
      {
        "de": "Du kommst aus der Schule.",
        "vi": "Bạn từ trường về.",
        "en": "You come from school."
      },
      {
        "de": "Er arbeitet im Büro.",
        "vi": "Anh ấy làm việc ở văn phòng.",
        "en": "He works in the office."
      },
      {
        "de": "Wir spielen im Garten.",
        "vi": "Chúng tôi chơi trong vườn.",
        "en": "We play in the garden."
      }
    ],
    "mistake": {
      "wrong": "Er wohnen in der Stadt.",
      "right": "Er wohnt in der Stadt.",
      "note": {
        "vi": "Với er/sie/es, động từ kết thúc bằng -t: wohnt.",
        "en": "With er/sie/es the verb ends in -t: wohnt."
      }
    },
    "compare_vi": {
      "vi": "Tiếng Việt giữ nguyên động từ: 'tôi ở', 'anh ấy ở'. Tiếng Đức đổi đuôi theo chủ ngữ.",
      "en": "Vietnamese keeps the verb the same: 'tôi ở', 'anh ấy ở'. German changes the ending for each subject."
    },
    "related": [
      "modalverben",
      "v2"
    ]
  },
  {
    "key": "weil_dass",
    "title": {
      "vi": "Mệnh đề weil và dass",
      "en": "Weil and dass clauses"
    },
    "rule": {
      "vi": "Sau weil và dass, động từ chia đứng cuối mệnh đề. Mệnh đề phụ luôn cách mệnh đề chính bằng dấu phẩy.",
      "en": "After weil and dass the conjugated verb goes to the end of the clause. A comma always separates the two clauses."
    },
    "pattern": "… , weil + Subjekt + … + Verb.",
    "examples": [
      {
        "de": "Ich gehe zur Bäckerei, weil ich Brot kaufen will.",
        "alt": "Weil ich Brot kaufen will, gehe ich zur Bäckerei.",
        "vi": "Tôi đến tiệm bánh vì tôi muốn mua bánh mì.",
        "en": "I'm going to the bakery because I want to buy bread."
      },
      {
        "de": "Ich weiß, dass sie in Berlin wohnt.",
        "vi": "Tôi biết rằng cô ấy sống ở Berlin.",
        "en": "I know that she lives in Berlin."
      }
    ],
    "mistake": {
      "wrong": "Ich gehe zur Bäckerei, weil ich will Brot kaufen.",
      "right": "Ich gehe zur Bäckerei, weil ich Brot kaufen will.",
      "note": {
        "vi": "Sau weil, động từ chia will phải đứng ở cuối mệnh đề.",
        "en": "After weil the conjugated verb will goes to the end of the clause."
      }
    },
    "compare_vi": {
      "vi": "Tiếng Việt giữ nguyên trật tự: 'vì tôi muốn mua'. Tiếng Đức đẩy động từ chia xuống cuối.",
      "en": "Vietnamese keeps the order: 'vì tôi muốn mua'. German pushes the conjugated verb to the end."
    },
    "related": [
      "nebensaetze",
      "v2"
    ]
  },
  {
    "key": "nebensaetze",
    "title": {
      "vi": "Mệnh đề phụ: wenn, ob, als, obwohl",
      "en": "Subordinate clauses: wenn, ob, als"
    },
    "rule": {
      "vi": "Sau wenn, als, ob, obwohl, damit, bevor, động từ chia đứng cuối. Nếu mệnh đề phụ đứng đầu câu, mệnh đề chính bắt đầu bằng động từ.",
      "en": "After wenn, als, ob, obwohl, damit, bevor the verb goes last. If this clause comes first, the main clause starts with a verb."
    },
    "pattern": "Wenn + Subjekt + … + Verb, + Verb + Subjekt + …",
    "examples": [
      {
        "de": "Wir bleiben zu Hause, wenn es regnet.",
        "alt": "Wenn es regnet, bleiben wir zu Hause.",
        "vi": "Nếu trời mưa, chúng tôi ở nhà.",
        "en": "If it rains, we stay at home."
      },
      {
        "de": "Ich gehe in den Park, obwohl ich müde bin.",
        "alt": "Obwohl ich müde bin, gehe ich in den Park.",
        "vi": "Mặc dù mệt, tôi vẫn ra công viên.",
        "en": "I go to the park although I'm tired."
      }
    ],
    "mistake": {
      "wrong": "Wenn es regnet, wir bleiben zu Hause.",
      "right": "Wenn es regnet, bleiben wir zu Hause.",
      "note": {
        "vi": "Sau mệnh đề wenn, động từ bleiben đứng trước wir.",
        "en": "After the wenn clause, bleiben comes before wir."
      }
    },
    "compare_vi": {
      "vi": "Tiếng Việt giữ nguyên: 'nếu trời mưa, chúng tôi ở nhà'. Tiếng Đức đưa động từ lên ngay sau dấu phẩy.",
      "en": "Vietnamese keeps the order: 'nếu trời mưa, chúng tôi ở nhà'. German puts the verb right after the comma."
    },
    "related": [
      "weil_dass",
      "v2",
      "relativsaetze"
    ]
  }
];

export async function grammarCards() {
  await new Promise((r) => setTimeout(r, 120));
  if (new URLSearchParams(location.search).get('grammarerr') === '1') throw new Error('Mock failure');
  return JSON.parse(JSON.stringify(CARDS));
}
