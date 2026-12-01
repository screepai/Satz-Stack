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
  },
  {
    "key": "zu_infinitiv",
    "title": {
      "vi": "Nguyên mẫu với zu: um … zu",
      "en": "zu-infinitives: um … zu"
    },
    "rule": {
      "vi": "um … zu = để, ohne … zu = mà không, statt … zu = thay vì. zu đứng ngay trước động từ cuối (tách: aufzustehen). Khác chủ ngữ dùng damit.",
      "en": "um … zu = in order to, ohne … zu = without, statt … zu = instead of. zu goes right before the last verb (aufzustehen). A different subject needs damit."
    },
    "pattern": "Hauptsatz, um + … + zu + Infinitiv.",
    "examples": [
      {
        "de": "Ich gehe zur Bäckerei, um einen Kuchen zu kaufen.",
        "alt": "Um einen Kuchen zu kaufen, gehe ich zur Bäckerei.",
        "vi": "Tôi đến tiệm bánh để mua một chiếc bánh ngọt.",
        "en": "I'm going to the bakery to buy a cake."
      },
      {
        "de": "Er geht in die Stadt, ohne seinen Pass zu nehmen.",
        "vi": "Anh ấy vào thành phố mà không mang hộ chiếu.",
        "en": "He goes into town without taking his passport."
      },
      {
        "de": "Wir versuchen, morgen früh aufzustehen.",
        "vi": "Chúng tôi cố gắng dậy sớm vào ngày mai.",
        "en": "We're trying to get up early tomorrow."
      }
    ],
    "mistake": {
      "wrong": "Wir versuchen, morgen früh zu aufstehen.",
      "right": "Wir versuchen, morgen früh aufzustehen.",
      "note": {
        "vi": "Aufstehen là động từ tách: chèn zu giữa auf và stehen thành aufzustehen.",
        "en": "Aufstehen is separable: insert zu between auf and stehen to form aufzustehen."
      }
    },
    "compare_vi": {
      "vi": "Tiếng Việt chỉ cần 'để + động từ'. Tiếng Đức thêm zu trước động từ cuối: um einen Kuchen zu kaufen.",
      "en": "Vietnamese just says 'để + verb'. German adds zu before the last verb: um einen Kuchen zu kaufen."
    },
    "related": [
      "nebensaetze",
      "trennbare_verben"
    ]
  },
  {
    "key": "konjunktionen",
    "title": {
      "vi": "Nối câu: und, aber, oder, denn",
      "en": "Joining: und, aber, oder, denn"
    },
    "rule": {
      "vi": "und, aber, oder, denn, sondern đứng ngoài mệnh đề nên động từ vẫn ở vị trí hai. Cần dấu phẩy trước aber, denn, sondern; sondern đi sau nicht/kein.",
      "en": "und, aber, oder, denn, sondern stand outside the clause, so the verb stays second. A comma comes before aber, denn, sondern; sondern follows nicht/kein."
    },
    "pattern": "Satz 1, aber/denn/sondern + Subjekt + Verb",
    "examples": [
      {
        "de": "Ich bleibe zu Hause, denn ich bin krank.",
        "vi": "Tôi ở nhà vì tôi bị ốm.",
        "en": "I'm staying at home because I'm ill."
      },
      {
        "de": "Sie trinkt keinen Kaffee, sondern Tee.",
        "vi": "Cô ấy không uống cà phê mà uống trà.",
        "en": "She isn't drinking coffee but tea."
      },
      {
        "de": "Er steht auf und frühstückt.",
        "vi": "Anh ấy dậy và ăn sáng.",
        "en": "He gets up and has breakfast."
      }
    ],
    "mistake": {
      "wrong": "Er kommt nicht, denn er müde ist.",
      "right": "Er kommt nicht, denn er ist müde.",
      "note": {
        "vi": "denn không đẩy động từ xuống cuối như weil: er ist, động từ vẫn ở vị trí hai.",
        "en": "denn doesn't send the verb to the end like weil: er ist, the verb stays second."
      }
    },
    "compare_vi": {
      "vi": "Tiếng Việt giữ trật tự câu: 'vì anh ấy mệt'. Tiếng Đức cũng giữ trật tự với denn, chỉ cần thêm dấu phẩy phía trước.",
      "en": "Vietnamese keeps the order: 'vì anh ấy mệt'. German also keeps the order after denn; it just needs a comma before it."
    },
    "related": [
      "v2",
      "nebensaetze",
      "weil_dass"
    ]
  },
  {
    "key": "fragen",
    "title": {
      "vi": "Câu hỏi: từ hỏi và có/không",
      "en": "Questions: W-words and yes/no"
    },
    "rule": {
      "vi": "Câu hỏi W: từ hỏi, rồi động từ, rồi chủ ngữ. Câu hỏi có/không: động từ đứng đầu. Câu hỏi gián tiếp: động từ chia đứng cuối, sau dấu phẩy.",
      "en": "W-question: question word, then verb, then subject. Yes/no question: the verb comes first. Indirect question: the finite verb goes last, after a comma."
    },
    "pattern": "Wo + Verb + Subjekt? / Verb + Subjekt + …?",
    "examples": [
      {
        "de": "Wo wohnt deine Oma?",
        "vi": "Bà của bạn sống ở đâu?",
        "en": "Where does your grandmother live?"
      },
      {
        "de": "Wohin fährst du?",
        "vi": "Bạn đi đâu?",
        "en": "Where are you going?"
      },
      {
        "de": "Lernst du Deutsch?",
        "vi": "Bạn có học tiếng Đức không?",
        "en": "Are you learning German?"
      },
      {
        "de": "Ich weiß nicht, wo du wohnst.",
        "vi": "Tôi không biết bạn sống ở đâu.",
        "en": "I don't know where you live."
      }
    ],
    "mistake": {
      "wrong": "Wo du wohnst?",
      "right": "Wo wohnst du?",
      "note": {
        "vi": "Trong câu hỏi W, động từ đứng ngay sau từ hỏi, trước chủ ngữ.",
        "en": "In a W-question the verb comes right after the question word, before the subject."
      }
    },
    "compare_vi": {
      "vi": "Tiếng Việt giữ trật tự câu kể: 'Bạn sống ở đâu?'. Tiếng Đức đảo động từ lên trước chủ ngữ: Wo wohnst du?",
      "en": "Vietnamese keeps statement order: 'Bạn sống ở đâu?'. German moves the verb before the subject: Wo wohnst du?"
    },
    "related": [
      "v2",
      "pronomen",
      "nebensaetze"
    ]
  },
  {
    "key": "hoeflichkeit",
    "title": {
      "vi": "Nói lịch sự: hätte gern, würde, könnte",
      "en": "Polite forms"
    },
    "rule": {
      "vi": "Dùng hätte gern, würde gern với nguyên mẫu, könnte trong câu hỏi và wäre trong cụm cố định.",
      "en": "Use hätte gern, würde gern + infinitive, könnte in questions, and wäre in fixed phrases."
    },
    "pattern": "Ich hätte gern … / Könnten Sie …?",
    "examples": [
      {
        "vi": "Tôi muốn một cốc nước ép.",
        "en": "I would like a juice.",
        "de": "Ich hätte gern einen Saft."
      },
      {
        "vi": "Ông/bà có thể đưa muối cho tôi không?",
        "en": "Could you pass me the salt?",
        "de": "Könnten Sie mir das Salz geben?"
      }
    ],
    "mistake": {
      "wrong": "Ich hättest gern einen Saft.",
      "right": "Ich hätte gern einen Saft.",
      "note": {
        "vi": "Chia hätte theo chủ ngữ ich.",
        "en": "Match hätte to the subject ich."
      }
    },
    "related": [
      "fragen",
      "modalverben"
    ]
  },
  {
    "key": "imperativ",
    "title": {
      "vi": "Câu mệnh lệnh",
      "en": "Imperative"
    },
    "rule": {
      "vi": "Động từ đứng đầu; du/ihr không có chủ ngữ, Sie cần Sie; phần tách đứng cuối.",
      "en": "Put the verb first; omit du/ihr, keep Sie, and put a separable particle last."
    },
    "pattern": "Verb + (Sie) + … + particle!",
    "examples": [
      {
        "vi": "Làm ơn mở cửa sổ!",
        "en": "Please open the window!",
        "de": "Öffne bitte das Fenster!"
      },
      {
        "vi": "Hãy cẩn thận nhé!",
        "en": "Please be careful!",
        "de": "Seid bitte vorsichtig!"
      }
    ],
    "mistake": {
      "wrong": "Du öffne das Fenster!",
      "right": "Öffne das Fenster!",
      "note": {
        "vi": "Không thêm du vào câu mệnh lệnh.",
        "en": "Do not add du to an imperative."
      }
    },
    "related": [
      "konjugation",
      "trennbare_verben"
    ]
  },
  {
    "key": "praeteritum",
    "title": {
      "vi": "Quá khứ: war, hatte, musste, es gab",
      "en": "Past: war, hatte, modals, es gab"
    },
    "rule": {
      "vi": "war, hatte và động từ khuyết thiếu có dạng quá khứ; es gab đi với Akkusativ.",
      "en": "Use past forms of sein, haben and modals; es gab takes an accusative object."
    },
    "pattern": "Subject + past modal + … + infinitive",
    "examples": [
      {
        "vi": "Chúng tôi đã phải đọc báo.",
        "en": "We were supposed to read the newspaper.",
        "de": "Wir sollten die Zeitung lesen."
      },
      {
        "vi": "Đã có một tai nạn.",
        "en": "There was an accident.",
        "de": "Es gab einen Unfall."
      }
    ],
    "mistake": {
      "wrong": "Es gab ein Unfall.",
      "right": "Es gab einen Unfall.",
      "note": {
        "vi": "es gab cần Akkusativ.",
        "en": "es gab takes the accusative."
      }
    },
    "related": [
      "perfekt",
      "modalverben"
    ]
  },
  {
    "key": "negation",
    "title": {
      "vi": "Phủ định: nicht và kein",
      "en": "Negation"
    },
    "rule": {
      "vi": "Kein phủ định danh từ có ein hoặc không có mạo từ. Nicht thường ở cuối, trước tính từ, cụm giới từ hoặc phần động từ cuối.",
      "en": "Kein negates nouns with an indefinite or zero article. Nicht goes at the end, before adjectives, prepositional phrases or closing verb parts."
    },
    "pattern": "kein + Nomen / nicht + Prädikat",
    "examples": [
      {
        "de": "Wir haben keine Fahrräder.",
        "vi": "Chúng tôi không có xe đạp.",
        "en": "We have no bicycles."
      },
      {
        "de": "Der Kaffee ist nicht kalt.",
        "vi": "Cà phê không lạnh.",
        "en": "The coffee is not cold."
      }
    ],
    "mistake": {
      "wrong": "Wir nicht kommen.",
      "right": "Wir kommen nicht.",
      "note": {
        "vi": "Không đặt nicht trước động từ chia như 'không' trong tiếng Việt.",
        "en": "Do not put nicht before the finite verb as Vietnamese does with 'không'."
      }
    },
    "compare_vi": {
      "vi": "Tiếng Việt dùng 'không'; tiếng Đức phân biệt nicht và kein. Doch bác lại câu hỏi phủ định.",
      "en": "Vietnamese uses 'không'; German distinguishes nicht and kein. Doch contradicts a negative question."
    },
    "related": [
      "v2",
      "fragen"
    ]
  }
];

export async function grammarCards() {
  await new Promise((r) => setTimeout(r, 120));
  if (new URLSearchParams(location.search).get('grammarerr') === '1') throw new Error('Mock failure');
  return JSON.parse(JSON.stringify(CARDS));
}
