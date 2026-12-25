export type ElementCategory =
  | 'alkali'
  | 'alkaline'
  | 'transition'
  | 'post-trans'
  | 'metalloid'
  | 'nonmetal'
  | 'halogen'
  | 'noble'
  | 'lanthanide'
  | 'actinide';

export interface ElementInfo {
  num: number;
  sym: string;
  name: string;
  nameRu: string;
  nameEn: string;
  mass: string;
  group: number;
  period: number;
  cat: ElementCategory;
  valency: string;
  oxidation: string;
}

/**
 * Complete 118-element IUPAC Periodic Table dataset (atomic numbers 1–118)
 * with localized names for Uzbek, Russian, and English and standard atomic weights.
 */
export const PERIODIC_ELEMENTS: ElementInfo[] = [
  { num: 1, sym: 'H', name: 'Vodorod', nameRu: 'Водород', nameEn: 'Hydrogen', mass: '1.008', group: 1, period: 1, cat: 'nonmetal', valency: 'I', oxidation: '+1, -1' },
  { num: 2, sym: 'He', name: 'Geliy', nameRu: 'Гелий', nameEn: 'Helium', mass: '4.003', group: 18, period: 1, cat: 'noble', valency: '0', oxidation: '0' },
  { num: 3, sym: 'Li', name: 'Litiy', nameRu: 'Литий', nameEn: 'Lithium', mass: '6.94', group: 1, period: 2, cat: 'alkali', valency: 'I', oxidation: '+1' },
  { num: 4, sym: 'Be', name: 'Berilliy', nameRu: 'Бериллий', nameEn: 'Beryllium', mass: '9.012', group: 2, period: 2, cat: 'alkaline', valency: 'II', oxidation: '+2' },
  { num: 5, sym: 'B', name: 'Bor', nameRu: 'Бор', nameEn: 'Boron', mass: '10.81', group: 13, period: 2, cat: 'metalloid', valency: 'III', oxidation: '-3, +3' },
  { num: 6, sym: 'C', name: 'Uglerod', nameRu: 'Углерод', nameEn: 'Carbon', mass: '12.01', group: 14, period: 2, cat: 'nonmetal', valency: 'II, IV', oxidation: '-4, +2, +4' },
  { num: 7, sym: 'N', name: 'Azot', nameRu: 'Азот', nameEn: 'Nitrogen', mass: '14.01', group: 15, period: 2, cat: 'nonmetal', valency: 'I–IV', oxidation: '-3..+5' },
  { num: 8, sym: 'O', name: 'Kislorod', nameRu: 'Кислород', nameEn: 'Oxygen', mass: '16.00', group: 16, period: 2, cat: 'nonmetal', valency: 'II', oxidation: '-2, -1, +2' },
  { num: 9, sym: 'F', name: 'Ftor', nameRu: 'Фтор', nameEn: 'Fluorine', mass: '19.00', group: 17, period: 2, cat: 'halogen', valency: 'I', oxidation: '-1' },
  { num: 10, sym: 'Ne', name: 'Neon', nameRu: 'Неон', nameEn: 'Neon', mass: '20.18', group: 18, period: 2, cat: 'noble', valency: '0', oxidation: '0' },
  { num: 11, sym: 'Na', name: 'Natriy', nameRu: 'Натрий', nameEn: 'Sodium', mass: '22.99', group: 1, period: 3, cat: 'alkali', valency: 'I', oxidation: '+1' },
  { num: 12, sym: 'Mg', name: 'Magniy', nameRu: 'Магний', nameEn: 'Magnesium', mass: '24.31', group: 2, period: 3, cat: 'alkaline', valency: 'II', oxidation: '+2' },
  { num: 13, sym: 'Al', name: 'Alyuminiy', nameRu: 'Алюминий', nameEn: 'Aluminium', mass: '26.98', group: 13, period: 3, cat: 'post-trans', valency: 'III', oxidation: '+3' },
  { num: 14, sym: 'Si', name: 'Kremniy', nameRu: 'Кремний', nameEn: 'Silicon', mass: '28.09', group: 14, period: 3, cat: 'metalloid', valency: 'IV', oxidation: '-4, +2, +4' },
  { num: 15, sym: 'P', name: 'Fosfor', nameRu: 'Фосфор', nameEn: 'Phosphorus', mass: '30.97', group: 15, period: 3, cat: 'nonmetal', valency: 'III, V', oxidation: '-3, +3, +5' },
  { num: 16, sym: 'S', name: 'Oltingugurt', nameRu: 'Сера', nameEn: 'Sulfur', mass: '32.06', group: 16, period: 3, cat: 'nonmetal', valency: 'II, IV, VI', oxidation: '-2, +4, +6' },
  { num: 17, sym: 'Cl', name: 'Xlor', nameRu: 'Хлор', nameEn: 'Chlorine', mass: '35.45', group: 17, period: 3, cat: 'halogen', valency: 'I–VII', oxidation: '-1, +1..+7' },
  { num: 18, sym: 'Ar', name: 'Argon', nameRu: 'Аргон', nameEn: 'Argon', mass: '39.95', group: 18, period: 3, cat: 'noble', valency: '0', oxidation: '0' },
  { num: 19, sym: 'K', name: 'Kaliy', nameRu: 'Калий', nameEn: 'Potassium', mass: '39.10', group: 1, period: 4, cat: 'alkali', valency: 'I', oxidation: '+1' },
  { num: 20, sym: 'Ca', name: 'Kalsiy', nameRu: 'Кальций', nameEn: 'Calcium', mass: '40.08', group: 2, period: 4, cat: 'alkaline', valency: 'II', oxidation: '+2' },
  { num: 21, sym: 'Sc', name: 'Skandiy', nameRu: 'Скандий', nameEn: 'Scandium', mass: '44.96', group: 3, period: 4, cat: 'transition', valency: 'III', oxidation: '+3' },
  { num: 22, sym: 'Ti', name: 'Titan', nameRu: 'Титан', nameEn: 'Titanium', mass: '47.87', group: 4, period: 4, cat: 'transition', valency: 'II, III, IV', oxidation: '+2, +3, +4' },
  { num: 23, sym: 'V', name: 'Vanadiy', nameRu: 'Ванадий', nameEn: 'Vanadium', mass: '50.94', group: 5, period: 4, cat: 'transition', valency: 'II–V', oxidation: '+2..+5' },
  { num: 24, sym: 'Cr', name: 'Xrom', nameRu: 'Хром', nameEn: 'Chromium', mass: '52.00', group: 6, period: 4, cat: 'transition', valency: 'II, III, VI', oxidation: '+2, +3, +6' },
  { num: 25, sym: 'Mn', name: 'Marganets', nameRu: 'Марганец', nameEn: 'Manganese', mass: '54.94', group: 7, period: 4, cat: 'transition', valency: 'II–VII', oxidation: '+2..+7' },
  { num: 26, sym: 'Fe', name: 'Temir', nameRu: 'Железо', nameEn: 'Iron', mass: '55.85', group: 8, period: 4, cat: 'transition', valency: 'II, III, VI', oxidation: '+2, +3, +6' },
  { num: 27, sym: 'Co', name: 'Kobalt', nameRu: 'Кобальт', nameEn: 'Cobalt', mass: '58.93', group: 9, period: 4, cat: 'transition', valency: 'II, III', oxidation: '+2, +3' },
  { num: 28, sym: 'Ni', name: 'Nikel', nameRu: 'Никель', nameEn: 'Nickel', mass: '58.69', group: 10, period: 4, cat: 'transition', valency: 'II, III', oxidation: '+2, +3' },
  { num: 29, sym: 'Cu', name: 'Mis', nameRu: 'Медь', nameEn: 'Copper', mass: '63.55', group: 11, period: 4, cat: 'transition', valency: 'I, II', oxidation: '+1, +2' },
  { num: 30, sym: 'Zn', name: 'Rux', nameRu: 'Цинк', nameEn: 'Zinc', mass: '65.38', group: 12, period: 4, cat: 'transition', valency: 'II', oxidation: '+2' },
  { num: 31, sym: 'Ga', name: 'Galliy', nameRu: 'Галлий', nameEn: 'Gallium', mass: '69.72', group: 13, period: 4, cat: 'post-trans', valency: 'III', oxidation: '+3' },
  { num: 32, sym: 'Ge', name: 'Germaniy', nameRu: 'Германий', nameEn: 'Germanium', mass: '72.63', group: 14, period: 4, cat: 'metalloid', valency: 'II, IV', oxidation: '+2, +4' },
  { num: 33, sym: 'As', name: 'Mishyak', nameRu: 'Мышьяк', nameEn: 'Arsenic', mass: '74.92', group: 15, period: 4, cat: 'metalloid', valency: 'III, V', oxidation: '-3, +3, +5' },
  { num: 34, sym: 'Se', name: 'Selen', nameRu: 'Селен', nameEn: 'Selenium', mass: '78.97', group: 16, period: 4, cat: 'nonmetal', valency: 'II, IV, VI', oxidation: '-2, +4, +6' },
  { num: 35, sym: 'Br', name: 'Brom', nameRu: 'Бром', nameEn: 'Bromine', mass: '79.90', group: 17, period: 4, cat: 'halogen', valency: 'I–VII', oxidation: '-1, +1..+7' },
  { num: 36, sym: 'Kr', name: 'Kripton', nameRu: 'Криптон', nameEn: 'Krypton', mass: '83.80', group: 18, period: 4, cat: 'noble', valency: '0, II', oxidation: '0, +2' },
  { num: 37, sym: 'Rb', name: 'Rubidiy', nameRu: 'Рубидий', nameEn: 'Rubidium', mass: '85.47', group: 1, period: 5, cat: 'alkali', valency: 'I', oxidation: '+1' },
  { num: 38, sym: 'Sr', name: 'Stronsiy', nameRu: 'Стронций', nameEn: 'Strontium', mass: '87.62', group: 2, period: 5, cat: 'alkaline', valency: 'II', oxidation: '+2' },
  { num: 39, sym: 'Y', name: 'Ittriy', nameRu: 'Иттрий', nameEn: 'Yttrium', mass: '88.91', group: 3, period: 5, cat: 'transition', valency: 'III', oxidation: '+3' },
  { num: 40, sym: 'Zr', name: 'Sirkoniy', nameRu: 'Цирконий', nameEn: 'Zirconium', mass: '91.22', group: 4, period: 5, cat: 'transition', valency: 'IV', oxidation: '+4' },
  { num: 41, sym: 'Nb', name: 'Niobiy', nameRu: 'Ниобий', nameEn: 'Niobium', mass: '92.91', group: 5, period: 5, cat: 'transition', valency: 'III, V', oxidation: '+3, +5' },
  { num: 42, sym: 'Mo', name: 'Molibden', nameRu: 'Молибден', nameEn: 'Molybdenum', mass: '95.95', group: 6, period: 5, cat: 'transition', valency: 'II–VI', oxidation: '+4, +6' },
  { num: 43, sym: 'Tc', name: 'Texnetsiy', nameRu: 'Технеций', nameEn: 'Technetium', mass: '98', group: 7, period: 5, cat: 'transition', valency: 'IV, VII', oxidation: '+4, +7' },
  { num: 44, sym: 'Ru', name: 'Ruteniy', nameRu: 'Рутений', nameEn: 'Ruthenium', mass: '101.07', group: 8, period: 5, cat: 'transition', valency: 'III, IV, VIII', oxidation: '+3, +4, +8' },
  { num: 45, sym: 'Rh', name: 'Rodiy', nameRu: 'Родий', nameEn: 'Rhodium', mass: '102.91', group: 9, period: 5, cat: 'transition', valency: 'III', oxidation: '+3' },
  { num: 46, sym: 'Pd', name: 'Palladiy', nameRu: 'Палладий', nameEn: 'Palladium', mass: '106.42', group: 10, period: 5, cat: 'transition', valency: 'II, IV', oxidation: '+2, +4' },
  { num: 47, sym: 'Ag', name: 'Kumush', nameRu: 'Серебро', nameEn: 'Silver', mass: '107.87', group: 11, period: 5, cat: 'transition', valency: 'I', oxidation: '+1' },
  { num: 48, sym: 'Cd', name: 'Kadmiy', nameRu: 'Кадмий', nameEn: 'Cadmium', mass: '112.41', group: 12, period: 5, cat: 'transition', valency: 'II', oxidation: '+2' },
  { num: 49, sym: 'In', name: 'Indiy', nameRu: 'Индий', nameEn: 'Indium', mass: '114.82', group: 13, period: 5, cat: 'post-trans', valency: 'III', oxidation: '+3' },
  { num: 50, sym: 'Sn', name: 'Qalay', nameRu: 'Олово', nameEn: 'Tin', mass: '118.71', group: 14, period: 5, cat: 'post-trans', valency: 'II, IV', oxidation: '+2, +4' },
  { num: 51, sym: 'Sb', name: 'Surma', nameRu: 'Сурьма', nameEn: 'Antimony', mass: '121.76', group: 15, period: 5, cat: 'metalloid', valency: 'III, V', oxidation: '-3, +3, +5' },
  { num: 52, sym: 'Te', name: 'Tellur', nameRu: 'Теллур', nameEn: 'Tellurium', mass: '127.60', group: 16, period: 5, cat: 'metalloid', valency: 'II, IV, VI', oxidation: '-2, +4, +6' },
  { num: 53, sym: 'I', name: 'Yod', nameRu: 'Иод', nameEn: 'Iodine', mass: '126.90', group: 17, period: 5, cat: 'halogen', valency: 'I–VII', oxidation: '-1, +1..+7' },
  { num: 54, sym: 'Xe', name: 'Ksenon', nameRu: 'Ксенон', nameEn: 'Xenon', mass: '131.29', group: 18, period: 5, cat: 'noble', valency: '0, II–VIII', oxidation: '0, +2..+8' },
  { num: 55, sym: 'Cs', name: 'Seziy', nameRu: 'Цезий', nameEn: 'Cesium', mass: '132.91', group: 1, period: 6, cat: 'alkali', valency: 'I', oxidation: '+1' },
  { num: 56, sym: 'Ba', name: 'Bariy', nameRu: 'Барий', nameEn: 'Barium', mass: '137.33', group: 2, period: 6, cat: 'alkaline', valency: 'II', oxidation: '+2' },
  { num: 57, sym: 'La', name: 'Lantan', nameRu: 'Лантан', nameEn: 'Lanthanum', mass: '138.91', group: 3, period: 6, cat: 'lanthanide', valency: 'III', oxidation: '+3' },
  { num: 58, sym: 'Ce', name: 'Seriy', nameRu: 'Церий', nameEn: 'Cerium', mass: '140.12', group: 3, period: 6, cat: 'lanthanide', valency: 'III, IV', oxidation: '+3, +4' },
  { num: 59, sym: 'Pr', name: 'Prazeodim', nameRu: 'Празеодим', nameEn: 'Praseodymium', mass: '140.91', group: 3, period: 6, cat: 'lanthanide', valency: 'III', oxidation: '+3' },
  { num: 60, sym: 'Nd', name: 'Neodim', nameRu: 'Неодим', nameEn: 'Neodymium', mass: '144.24', group: 3, period: 6, cat: 'lanthanide', valency: 'III', oxidation: '+3' },
  { num: 61, sym: 'Pm', name: 'Prometiy', nameRu: 'Прометий', nameEn: 'Promethium', mass: '145', group: 3, period: 6, cat: 'lanthanide', valency: 'III', oxidation: '+3' },
  { num: 62, sym: 'Sm', name: 'Samariy', nameRu: 'Самарий', nameEn: 'Samarium', mass: '150.36', group: 3, period: 6, cat: 'lanthanide', valency: 'II, III', oxidation: '+2, +3' },
  { num: 63, sym: 'Eu', name: 'Yevropiy', nameRu: 'Европий', nameEn: 'Europium', mass: '151.96', group: 3, period: 6, cat: 'lanthanide', valency: 'II, III', oxidation: '+2, +3' },
  { num: 64, sym: 'Gd', name: 'Gadoliniy', nameRu: 'Гадолиний', nameEn: 'Gadolinium', mass: '157.25', group: 3, period: 6, cat: 'lanthanide', valency: 'III', oxidation: '+3' },
  { num: 65, sym: 'Tb', name: 'Terbiy', nameRu: 'Тербий', nameEn: 'Terbium', mass: '158.93', group: 3, period: 6, cat: 'lanthanide', valency: 'III', oxidation: '+3' },
  { num: 66, sym: 'Dy', name: 'Disproziy', nameRu: 'Диспрозий', nameEn: 'Dysprosium', mass: '162.50', group: 3, period: 6, cat: 'lanthanide', valency: 'III', oxidation: '+3' },
  { num: 67, sym: 'Ho', name: 'Golmiy', nameRu: 'Гольмий', nameEn: 'Holmium', mass: '164.93', group: 3, period: 6, cat: 'lanthanide', valency: 'III', oxidation: '+3' },
  { num: 68, sym: 'Er', name: 'Erbiy', nameRu: 'Эрбий', nameEn: 'Erbium', mass: '167.26', group: 3, period: 6, cat: 'lanthanide', valency: 'III', oxidation: '+3' },
  { num: 69, sym: 'Tm', name: 'Tuliy', nameRu: 'Тулий', nameEn: 'Thulium', mass: '168.93', group: 3, period: 6, cat: 'lanthanide', valency: 'III', oxidation: '+3' },
  { num: 70, sym: 'Yb', name: 'Itterbiy', nameRu: 'Иттербий', nameEn: 'Ytterbium', mass: '173.05', group: 3, period: 6, cat: 'lanthanide', valency: 'II, III', oxidation: '+2, +3' },
  { num: 71, sym: 'Lu', name: 'Lyutetsiy', nameRu: 'Лютеций', nameEn: 'Lutetium', mass: '174.97', group: 3, period: 6, cat: 'lanthanide', valency: 'III', oxidation: '+3' },
  { num: 72, sym: 'Hf', name: 'Gafniy', nameRu: 'Гафний', nameEn: 'Hafnium', mass: '178.49', group: 4, period: 6, cat: 'transition', valency: 'IV', oxidation: '+4' },
  { num: 73, sym: 'Ta', name: 'Tantal', nameRu: 'Тантал', nameEn: 'Tantalum', mass: '180.95', group: 5, period: 6, cat: 'transition', valency: 'V', oxidation: '+5' },
  { num: 74, sym: 'W', name: 'Volfram', nameRu: 'Вольфрам', nameEn: 'Tungsten', mass: '183.84', group: 6, period: 6, cat: 'transition', valency: 'II–VI', oxidation: '+4, +6' },
  { num: 75, sym: 'Re', name: 'Reniy', nameRu: 'Рений', nameEn: 'Rhenium', mass: '186.21', group: 7, period: 6, cat: 'transition', valency: 'IV, VI, VII', oxidation: '+4, +7' },
  { num: 76, sym: 'Os', name: 'Osmiy', nameRu: 'Осмий', nameEn: 'Osmium', mass: '190.23', group: 8, period: 6, cat: 'transition', valency: 'IV, VIII', oxidation: '+4, +8' },
  { num: 77, sym: 'Ir', name: 'Iridiy', nameRu: 'Иридий', nameEn: 'Iridium', mass: '192.22', group: 9, period: 6, cat: 'transition', valency: 'III, IV', oxidation: '+3, +4' },
  { num: 78, sym: 'Pt', name: 'Platina', nameRu: 'Платина', nameEn: 'Platinum', mass: '195.08', group: 10, period: 6, cat: 'transition', valency: 'II, IV', oxidation: '+2, +4' },
  { num: 79, sym: 'Au', name: 'Oltin', nameRu: 'Золото', nameEn: 'Gold', mass: '196.97', group: 11, period: 6, cat: 'transition', valency: 'I, III', oxidation: '+1, +3' },
  { num: 80, sym: 'Hg', name: 'Simob', nameRu: 'Ртуть', nameEn: 'Mercury', mass: '200.59', group: 12, period: 6, cat: 'transition', valency: 'I, II', oxidation: '+1, +2' },
  { num: 81, sym: 'Tl', name: 'Talliy', nameRu: 'Таллий', nameEn: 'Thallium', mass: '204.38', group: 13, period: 6, cat: 'post-trans', valency: 'I, III', oxidation: '+1, +3' },
  { num: 82, sym: 'Pb', name: "Qo'rg'oshin", nameRu: 'Свинец', nameEn: 'Lead', mass: '207.20', group: 14, period: 6, cat: 'post-trans', valency: 'II, IV', oxidation: '+2, +4' },
  { num: 83, sym: 'Bi', name: 'Vismut', nameRu: 'Висмут', nameEn: 'Bismuth', mass: '208.98', group: 15, period: 6, cat: 'post-trans', valency: 'III, V', oxidation: '+3, +5' },
  { num: 84, sym: 'Po', name: 'Poloniy', nameRu: 'Полоний', nameEn: 'Polonium', mass: '209', group: 16, period: 6, cat: 'post-trans', valency: 'II, IV', oxidation: '+2, +4' },
  { num: 85, sym: 'At', name: 'Astat', nameRu: 'Астат', nameEn: 'Astatine', mass: '210', group: 17, period: 6, cat: 'halogen', valency: 'I', oxidation: '-1, +1' },
  { num: 86, sym: 'Rn', name: 'Radon', nameRu: 'Радон', nameEn: 'Radon', mass: '222', group: 18, period: 6, cat: 'noble', valency: '0', oxidation: '0' },
  { num: 87, sym: 'Fr', name: 'Fransiy', nameRu: 'Франций', nameEn: 'Francium', mass: '223', group: 1, period: 7, cat: 'alkali', valency: 'I', oxidation: '+1' },
  { num: 88, sym: 'Ra', name: 'Radiy', nameRu: 'Радий', nameEn: 'Radium', mass: '226', group: 2, period: 7, cat: 'alkaline', valency: 'II', oxidation: '+2' },
  { num: 89, sym: 'Ac', name: 'Aktiniy', nameRu: 'Актиний', nameEn: 'Actinium', mass: '227', group: 3, period: 7, cat: 'actinide', valency: 'III', oxidation: '+3' },
  { num: 90, sym: 'Th', name: 'Toriy', nameRu: 'Торий', nameEn: 'Thorium', mass: '232.04', group: 3, period: 7, cat: 'actinide', valency: 'IV', oxidation: '+4' },
  { num: 91, sym: 'Pa', name: 'Protaktiniy', nameRu: 'Протактиний', nameEn: 'Protactinium', mass: '231.04', group: 3, period: 7, cat: 'actinide', valency: 'IV, V', oxidation: '+4, +5' },
  { num: 92, sym: 'U', name: 'Uran', nameRu: 'Уран', nameEn: 'Uranium', mass: '238.03', group: 3, period: 7, cat: 'actinide', valency: 'IV, VI', oxidation: '+4, +6' },
  { num: 93, sym: 'Np', name: 'Neptuniy', nameRu: 'Нептуний', nameEn: 'Neptunium', mass: '237', group: 3, period: 7, cat: 'actinide', valency: 'III–VI', oxidation: '+5' },
  { num: 94, sym: 'Pu', name: 'Plutoniy', nameRu: 'Плутоний', nameEn: 'Plutonium', mass: '244', group: 3, period: 7, cat: 'actinide', valency: 'III–VI', oxidation: '+4' },
  { num: 95, sym: 'Am', name: 'Ameritsiy', nameRu: 'Америций', nameEn: 'Americium', mass: '243', group: 3, period: 7, cat: 'actinide', valency: 'III', oxidation: '+3' },
  { num: 96, sym: 'Cm', name: 'Kyuriy', nameRu: 'Кюрий', nameEn: 'Curium', mass: '247', group: 3, period: 7, cat: 'actinide', valency: 'III', oxidation: '+3' },
  { num: 97, sym: 'Bk', name: 'Berkliy', nameRu: 'Берклий', nameEn: 'Berkelium', mass: '247', group: 3, period: 7, cat: 'actinide', valency: 'III, IV', oxidation: '+3, +4' },
  { num: 98, sym: 'Cf', name: 'Kaliforniy', nameRu: 'Калифорний', nameEn: 'Californium', mass: '251', group: 3, period: 7, cat: 'actinide', valency: 'III', oxidation: '+3' },
  { num: 99, sym: 'Es', name: 'Eynshteyniy', nameRu: 'Эйнштейний', nameEn: 'Einsteinium', mass: '252', group: 3, period: 7, cat: 'actinide', valency: 'III', oxidation: '+3' },
  { num: 100, sym: 'Fm', name: 'Fermiy', nameRu: 'Фермий', nameEn: 'Fermium', mass: '257', group: 3, period: 7, cat: 'actinide', valency: 'III', oxidation: '+3' },
  { num: 101, sym: 'Md', name: 'Mendeleviy', nameRu: 'Менделевий', nameEn: 'Mendelevium', mass: '258', group: 3, period: 7, cat: 'actinide', valency: 'II, III', oxidation: '+3' },
  { num: 102, sym: 'No', name: 'Nobeliy', nameRu: 'Нобелий', nameEn: 'Nobelium', mass: '259', group: 3, period: 7, cat: 'actinide', valency: 'II, III', oxidation: '+2, +3' },
  { num: 103, sym: 'Lr', name: 'Lourensiy', nameRu: 'Лоуренсий', nameEn: 'Lawrencium', mass: '266', group: 3, period: 7, cat: 'actinide', valency: 'III', oxidation: '+3' },
  { num: 104, sym: 'Rf', name: 'Rezerfordiy', nameRu: 'Резерфордий', nameEn: 'Rutherfordium', mass: '267', group: 4, period: 7, cat: 'transition', valency: 'IV', oxidation: '+4' },
  { num: 105, sym: 'Db', name: 'Dubniy', nameRu: 'Дубний', nameEn: 'Dubnium', mass: '268', group: 5, period: 7, cat: 'transition', valency: 'V', oxidation: '+5' },
  { num: 106, sym: 'Sg', name: 'Siborgiy', nameRu: 'Сиборгий', nameEn: 'Seaborgium', mass: '269', group: 6, period: 7, cat: 'transition', valency: 'VI', oxidation: '+6' },
  { num: 107, sym: 'Bh', name: 'Boriy', nameRu: 'Борий', nameEn: 'Bohrium', mass: '270', group: 7, period: 7, cat: 'transition', valency: 'VII', oxidation: '+7' },
  { num: 108, sym: 'Hs', name: 'Xassiy', nameRu: 'Хассий', nameEn: 'Hassium', mass: '277', group: 8, period: 7, cat: 'transition', valency: 'VIII', oxidation: '+8' },
  { num: 109, sym: 'Mt', name: 'Meytneriy', nameRu: 'Мейтнерий', nameEn: 'Meitnerium', mass: '278', group: 9, period: 7, cat: 'transition', valency: '—', oxidation: '—' },
  { num: 110, sym: 'Ds', name: 'Darmshtadtiy', nameRu: 'Дармштадтий', nameEn: 'Darmstadtium', mass: '281', group: 10, period: 7, cat: 'transition', valency: '—', oxidation: '—' },
  { num: 111, sym: 'Rg', name: 'Rentgeniy', nameRu: 'Рентгений', nameEn: 'Roentgenium', mass: '282', group: 11, period: 7, cat: 'transition', valency: '—', oxidation: '—' },
  { num: 112, sym: 'Cn', name: 'Kopernitsiy', nameRu: 'Коперниций', nameEn: 'Copernicium', mass: '285', group: 12, period: 7, cat: 'transition', valency: 'II', oxidation: '+2' },
  { num: 113, sym: 'Nh', name: 'Nixoniy', nameRu: 'Нихоний', nameEn: 'Nihonium', mass: '286', group: 13, period: 7, cat: 'post-trans', valency: 'I, III', oxidation: '+1, +3' },
  { num: 114, sym: 'Fl', name: 'Fleroviy', nameRu: 'Флеровий', nameEn: 'Flerovium', mass: '289', group: 14, period: 7, cat: 'post-trans', valency: 'II', oxidation: '+2' },
  { num: 115, sym: 'Mc', name: 'Moskoviy', nameRu: 'Московий', nameEn: 'Moscovium', mass: '290', group: 15, period: 7, cat: 'post-trans', valency: 'I, III', oxidation: '+1, +3' },
  { num: 116, sym: 'Lv', name: 'Livermoriy', nameRu: 'Ливерморий', nameEn: 'Livermorium', mass: '293', group: 16, period: 7, cat: 'post-trans', valency: 'II', oxidation: '+2' },
  { num: 117, sym: 'Ts', name: 'Tennessin', nameRu: 'Теннессин', nameEn: 'Tennessine', mass: '294', group: 17, period: 7, cat: 'halogen', valency: 'I', oxidation: '-1, +1' },
  { num: 118, sym: 'Og', name: 'Oganeson', nameRu: 'Оганесон', nameEn: 'Oganesson', mass: '294', group: 18, period: 7, cat: 'noble', valency: '0', oxidation: '0' },
];
