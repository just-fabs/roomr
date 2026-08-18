// Navigationstypen für Roomr
import type { NativeStackScreenProps } from '@react-navigation/native-stack';

export type RootStackParamList = {
  Rooms: undefined;
  RoomDetail: { roomId: number };
};

export type RoomsNavProps = NativeStackScreenProps<RootStackParamList, 'Rooms'>;
export type RoomDetailNavProps = NativeStackScreenProps<RootStackParamList, 'RoomDetail'>;
