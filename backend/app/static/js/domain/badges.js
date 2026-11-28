// This list mirrors BADGE_DEFINITIONS in backend/app/services/gamification.py.
// It only exists so the profile page can show locked badges too (ones the
// student hasn't earned yet), which the backend never sends on their own.
// If a badge is added on the backend, add the same entry here too.
export const BADGE_CATALOG = [
  {
    id: "first_challenge",
    name: "First Challenge",
    description: "Completed your first EduAgent challenge."
  },
  {
    id: "streak_3",
    name: "Streak Starter",
    description: "Kept a 3-day streak going."
  },
  {
    id: "streak_7",
    name: "Week Warrior",
    description: "Kept a 7-day streak going."
  },
  {
    id: "streak_14",
    name: "Fortnight Focus",
    description: "Kept a 14-day streak going."
  },
  {
    id: "level_5",
    name: "Level 5",
    description: "Reached level 5."
  },
  {
    id: "level_10",
    name: "Level 10",
    description: "Reached level 10."
  },
  {
    id: "perfect_score",
    name: "Perfect Score",
    description: "Scored 100 on a challenge."
  },
  {
    id: "veteran",
    name: "Veteran",
    description: "Submitted 10 challenges."
  },
  {
    id: "scholar",
    name: "Scholar",
    description: "Submitted 25 challenges."
  },
  {
    id: "perfectionist",
    name: "Perfectionist",
    description: "Scored 100 on 3 different challenges."
  }
];
