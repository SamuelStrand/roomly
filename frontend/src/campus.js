const campusNames = new Set([
  'KBTU Main Building', 'Главный корпус КБТУ', 'ҚБТУ бас ғимараты',
]);

const photos = {
  'CW-1': {
    image: '/photos/halyk-academy.jpg',
    imageLabel: 'designPreview',
    source: 'https://v-time.kz/project/dizain_kovorkinga_Halyk_Academy.html',
  },
  '461': {
    image: '/photos/studio.jpg',
    imageLabel: 'illustration',
    source: 'https://kbtu.edu.kz/ru/activity/3835-v-kbtu-sostoitsya-vstrecha-s-james-abdey-lse',
  },
  IH: {
    image: '/photos/independence-hall.jpg',
    source: 'https://informburo.kz/stati/v-almaty-otkryli-kruglyy-zal-gde-prinimali-zakon-o-nezavisimosti-kazahstana-reportazh.html',
  },
};

export function addCampusPhoto(room) {
  return campusNames.has(room.building.name) ? { ...room, ...photos[room.number] } : room;
}
