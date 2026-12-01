export interface LearningTrack {
  id: string;
  title: string;
  detail: string;
  art: number;
}

export const LEARNING_TRACKS: LearningTrack[] = [
  {
    id: 'history',
    title: 'History',
    detail: 'Explore how people made, used, and shared objects across time.',
    art: require('../../../assets/images/ArtThemeCraft.png'),
  },
  {
    id: 'food-culture',
    title: 'Food culture',
    detail: 'Markets, kitchens, and the objects that carry a meal.',
    art: require('../../../assets/images/ArtThemeFood.png'),
  },
  {
    id: 'festivals-and-rituals',
    title: 'Festivals and rituals',
    detail: 'Lanterns, offerings, and what a celebration leaves behind.',
    art: require('../../../assets/images/ArtThemeFestivals.png'),
  },
  {
    id: 'street-life',
    title: 'Street life',
    detail: 'Signs, stalls, and the tools of a city street.',
    art: require('../../../assets/images/ArtThemeStreet.png'),
  },
  {
    id: 'craft-and-trade',
    title: 'Craft and trade',
    detail: 'Workshops, materials, and objects people make to sell.',
    art: require('../../../assets/images/ArtThemeCraft.png'),
  },
];

export const ARTIFACT_TRACKS = ['food-culture', 'street-life', 'festivals-and-rituals', 'craft-and-trade', 'history'];

export function trackTitle(id: string): string {
  return LEARNING_TRACKS.find(track => track.id === id)?.title ?? id;
}
