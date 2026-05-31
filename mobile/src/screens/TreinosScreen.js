import React, { useEffect, useState, useCallback } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity,
  RefreshControl, ActivityIndicator, Alert, TextInput, Modal,
} from 'react-native';
import api from '../services/api';

export default function TreinosScreen() {
  const [treinoAtivo, setTreinoAtivo] = useState(null);
  const [selectedBloco, setSelectedBloco] = useState('A');
  const [refreshing, setRefreshing] = useState(false);
  const [loading, setLoading] = useState(true);
  const [modalVisible, setModalVisible] = useState(false);
  const [cargas, setCargas] = useState('');

  const loadTreino = useCallback(async () => {
    try {
      const data = await api.treinoAtivo();
      setTreinoAtivo(data.treino);
    } catch (e) {
      // ignore
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadTreino();
  }, [loadTreino]);

  const onRefresh = async () => {
    setRefreshing(true);
    await loadTreino();
    setRefreshing(false);
  };

  async function handleIniciarTreino() {
    if (!cargas.trim()) {
      Alert.alert('Erro', 'Anote as cargas utilizadas');
      return;
    }
    try {
      await api.iniciarTreino(`TREINO ${selectedBloco}`, cargas);
      Alert.alert('Sucesso', 'Treino registrado!');
      setModalVisible(false);
      setCargas('');
    } catch (e) {
      Alert.alert('Erro', e.message);
    }
  }

  if (loading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color="#e94560" />
      </View>
    );
  }

  if (!treinoAtivo) {
    return (
      <View style={styles.center}>
        <Text style={styles.emptyText}>Nenhum treino ativo no momento</Text>
      </View>
    );
  }

  const blocos = treinoAtivo.blocos || {};
  const letras = Object.keys(blocos).filter(k => blocos[k]);

  return (
    <View style={styles.container}>
      <View style={styles.tabRow}>
        {letras.map(letra => (
          <TouchableOpacity
            key={letra}
            style={[styles.tab, selectedBloco === letra && styles.tabActive]}
            onPress={() => setSelectedBloco(letra)}
          >
            <Text style={[styles.tabText, selectedBloco === letra && styles.tabTextActive]}>
              TREINO {letra}
            </Text>
          </TouchableOpacity>
        ))}
      </View>

      <ScrollView
        style={styles.content}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
      >
        <View style={styles.workoutCard}>
          <Text style={styles.workoutTitle}>💪 TREINO {selectedBloco}</Text>
          <Text style={styles.workoutText}>{blocos[selectedBloco]}</Text>
        </View>

        <TouchableOpacity
          style={styles.startButton}
          onPress={() => setModalVisible(true)}
        >
          <Text style={styles.startButtonText}>Registrar Treino</Text>
        </TouchableOpacity>
      </ScrollView>

      <Modal visible={modalVisible} transparent animationType="slide">
        <View style={styles.modalOverlay}>
          <View style={styles.modalContent}>
            <Text style={styles.modalTitle}>Registrar TREINO {selectedBloco}</Text>
            <TextInput
              style={styles.modalInput}
              placeholder="Ex: Carga: 20kg - 4x12"
              placeholderTextColor="#888"
              value={cargas}
              onChangeText={setCargas}
              multiline
            />
            <View style={styles.modalButtons}>
              <TouchableOpacity
                style={styles.modalButtonCancel}
                onPress={() => { setModalVisible(false); setCargas(''); }}
              >
                <Text style={styles.modalButtonText}>Cancelar</Text>
              </TouchableOpacity>
              <TouchableOpacity
                style={styles.modalButtonConfirm}
                onPress={handleIniciarTreino}
              >
                <Text style={styles.modalButtonText}>Salvar</Text>
              </TouchableOpacity>
            </View>
          </View>
        </View>
      </Modal>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  center: { flex: 1, backgroundColor: '#1a1a2e', justifyContent: 'center', alignItems: 'center' },
  emptyText: { color: '#888', fontSize: 16 },
  tabRow: {
    flexDirection: 'row', backgroundColor: '#16213e',
    paddingVertical: 8, paddingHorizontal: 8,
  },
  tab: {
    paddingHorizontal: 14, paddingVertical: 8, borderRadius: 8,
    marginHorizontal: 3, backgroundColor: '#0f3460',
  },
  tabActive: { backgroundColor: '#e94560' },
  tabText: { color: '#888', fontSize: 12, fontWeight: 'bold' },
  tabTextActive: { color: '#fff' },
  content: { flex: 1, padding: 16 },
  workoutCard: {
    backgroundColor: '#16213e', borderRadius: 16, padding: 20,
    borderWidth: 1, borderColor: '#0f3460',
  },
  workoutTitle: { fontSize: 20, fontWeight: 'bold', color: '#e94560', marginBottom: 16 },
  workoutText: { color: '#ccc', fontSize: 14, lineHeight: 22 },
  startButton: {
    backgroundColor: '#e94560', borderRadius: 12, padding: 16,
    alignItems: 'center', marginTop: 20, marginBottom: 40,
  },
  startButtonText: { color: '#fff', fontSize: 18, fontWeight: 'bold' },
  modalOverlay: {
    flex: 1, backgroundColor: 'rgba(0,0,0,0.7)',
    justifyContent: 'center', padding: 24,
  },
  modalContent: {
    backgroundColor: '#16213e', borderRadius: 16, padding: 24,
    borderWidth: 1, borderColor: '#0f3460',
  },
  modalTitle: { fontSize: 18, fontWeight: 'bold', color: '#fff', marginBottom: 16 },
  modalInput: {
    backgroundColor: '#1a1a2e', borderRadius: 12, padding: 14,
    color: '#fff', fontSize: 15, minHeight: 80,
    borderWidth: 1, borderColor: '#0f3460',
  },
  modalButtons: { flexDirection: 'row', justifyContent: 'space-between', marginTop: 20 },
  modalButtonCancel: {
    backgroundColor: '#555', borderRadius: 10, padding: 12, flex: 1, marginRight: 8,
    alignItems: 'center',
  },
  modalButtonConfirm: {
    backgroundColor: '#e94560', borderRadius: 10, padding: 12, flex: 1, marginLeft: 8,
    alignItems: 'center',
  },
  modalButtonText: { color: '#fff', fontWeight: 'bold', fontSize: 15 },
});
