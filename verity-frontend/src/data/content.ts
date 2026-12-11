import type { IconName } from '../components/Icon'

/**
 * Questions only. Answers always come from the backend's checked cards.
 * The wording matches each card's main question, so tapping one finds its card.
 * C-103 and C-113 are left out of suggestions until they have an official answer.
 */
export const QUESTIONS: Record<string, string> = {
  'C-101': 'How do I check if I am registered to vote?',
  'C-102': 'What documents do I need to register?',
  'C-104': 'What if my PVC is lost or damaged?',
  'C-105': 'Can I vote without a PVC?',
  'C-106': 'What time do polling units open and close?',
  'C-107': 'How do I find my polling unit?',
  'C-108': 'Can I take a photo of my ballot?',
  'C-109': 'What support exists for voters with disabilities?',
  'C-110': 'Can someone assist me to vote if I cannot see or read?',
  'C-111': 'How are results announced?',
  'C-112': 'Who can declare the official election result?',
  'C-114': 'Is my vote secret?',
  'C-115': 'How can I check a viral election message?',
  'C-116': 'Where can I find official election information?',
  'C-117': 'Who is allowed to observe an election?',
  'C-118': 'What happens if I am in the queue when polls close?',
  'C-119': 'Can I transfer my registration to a new location?',
  'C-120': 'Can I vote if I am outside my state?',
  'C-122': 'What is the minimum age to vote?',
}

export interface Stage {
  id: string
  title: string
  summary: string
  icon: IconName
  cards: string[]
}

/** The path a voter walks, in order. */
export const STAGES: Stage[] = [
  { id: 'register', title: 'Register', summary: 'Your name on the voters’ register.', icon: 'edit', cards: ['C-122', 'C-102', 'C-101', 'C-119'] },
  { id: 'pvc', title: 'Your PVC', summary: 'The voter card you take with you.', icon: 'id', cards: ['C-105', 'C-104'] },
  { id: 'prepare', title: 'Get ready', summary: 'Where to go and what help is there.', icon: 'pin', cards: ['C-107', 'C-120', 'C-109', 'C-110', 'C-116', 'C-115'] },
  { id: 'vote', title: 'Voting day', summary: 'At the polling unit.', icon: 'vote', cards: ['C-106', 'C-118', 'C-108', 'C-114'] },
  { id: 'results', title: 'After you vote', summary: 'Counting, results and observers.', icon: 'chart', cards: ['C-111', 'C-112', 'C-117'] },
]

export const POPULAR = ['C-105', 'C-106', 'C-107', 'C-104', 'C-109', 'C-111']

export function stageOf(cardId: string | null | undefined): Stage | undefined {
  return STAGES.find((s) => cardId && s.cards.includes(cardId))
}

/** Where to go after an answer: the rest of that stage, then the start of the next. */
export function nextQuestions(cardId: string | null | undefined, asked: string[]): string[] {
  const done = new Set(asked.map((q) => q.trim().toLowerCase()))
  const stage = stageOf(cardId)
  let ids = POPULAR
  if (stage) {
    const following = STAGES[(STAGES.indexOf(stage) + 1) % STAGES.length]
    ids = [...stage.cards.filter((c) => c !== cardId), ...following.cards, ...POPULAR]
  }
  const list = [...new Set(ids)].map((id) => QUESTIONS[id]).filter((q) => !done.has(q.toLowerCase()))
  return list.slice(0, 3)
}

export const SOURCES = [
  {
    title: 'Electoral Act, 2026',
    about: 'The law that governs registration, voting, counting and electoral offences.',
    url: 'https://inecnigeria.org/documents/Electoral-Act-2026.pdf',
  },
  {
    title: 'Regulations and Guidelines for the Conduct of Elections, 2026',
    about: 'INEC’s step-by-step rules for polling units and election day.',
    url: 'https://inecnigeria.org/documents/guidelines/REGULATIONS-AND-GUIDELINES-FOR-2026.pdf',
  },
]

export const INEC_SITE = 'https://inecnigeria.org'
export const REPO_URL = 'https://github.com/HenryTech12/Verity'
