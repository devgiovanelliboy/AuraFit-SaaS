import React from 'react';
import { createBottomTabNavigator } from '@react-navigation/bottom-tabs';
import { Text } from 'react-native';
import PersonalHomeScreen from './PersonalHomeScreen';
import PersonalAlunosScreen from './PersonalAlunosScreen';
import PersonalAgendaScreen from './PersonalAgendaScreen';

const Tab = createBottomTabNavigator();

export default function PersonalTabs() {
  return (
    <Tab.Navigator
      screenOptions={{
        headerStyle: { backgroundColor: '#1a1a2e' },
        headerTintColor: '#fff',
        tabBarStyle: { backgroundColor: '#1a1a2e', borderTopColor: '#0f3460' },
        tabBarActiveTintColor: '#e94560',
        tabBarInactiveTintColor: '#888',
      }}
    >
      <Tab.Screen
        name="PersonalHome"
        component={PersonalHomeScreen}
        options={{
          title: 'Início',
          tabBarIcon: ({ color }) => <Text style={{ color, fontSize: 20 }}>🏠</Text>,
        }}
      />
      <Tab.Screen
        name="PersonalAlunos"
        component={PersonalAlunosScreen}
        options={{
          title: 'Alunos',
          tabBarIcon: ({ color }) => <Text style={{ color, fontSize: 20 }}>👥</Text>,
        }}
      />
      <Tab.Screen
        name="PersonalAgenda"
        component={PersonalAgendaScreen}
        options={{
          title: 'Agenda',
          tabBarIcon: ({ color }) => <Text style={{ color, fontSize: 20 }}>📅</Text>,
        }}
      />
    </Tab.Navigator>
  );
}
