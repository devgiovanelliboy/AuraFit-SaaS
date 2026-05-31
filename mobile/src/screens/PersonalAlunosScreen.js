import React, { useEffect, useState, useCallback } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity,
  RefreshControl, ActivityIndicator, Alert, TextInput, Modal,
} from 'react-native';
import api from '../services/api';

export default function PersonalAlunosScreen() {
  const [alunos, setAlunos] = useState([]);
  const [pendentes, setPendentes] = useState([]);
  const [refreshing, setRefreshing] = useState(false);
  const [loading, setLoading] = useState(true);
  const [selectedAluno, setSelectedAluno] = useState(null);
  const [alunoDetail, setAlunoDetail] = useState(null);
  const [showCriarTreino, setShowCriarTreino] = useState(false);
  const [criarForm, setCriarForm] = useState({ objetivo: 'Hipertrofia', foco: 'Corpo Inteiro', nivel: 'Intermediário', dias: '5' });

  const load = useCallback(async () => {
    try {
      const data = await api.personalAlunos();
      setAlunos(data.alunos);
      setPendentes(data.pendentes);
    } catch (e) {
      // ignore
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const onRefresh = async () => {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  };

  async function loadAlunoDetail(email) {
    try {
      const data = await api.personalVerTreino(email);
      setAlunoDetail(data);
      return data;
    } catch (e) {
      Alert.alert('Erro', e.message);
    }
  }

  async function handleCriarTreino() {
    if (!selectedAluno) return;
    try {
      const data = await api.personalCriarTreino(selectedAluno.email, criarForm);
      Alert.alert('Sucesso', 'Treino criado! Revise antes de aprovar.');
      setShowCriarTreino(false);
      loadAlunoDetail(selectedAluno.email);
      load();
    } catch (e) {
      Alert.alert('Erro', e.message);
    }
  }

  async function handleAprovarTreino(id) {
    if (!selectedAluno) return;
    try {
      await api.personalAprovarTreino(selectedAluno.email, id, {});
      Alert.alert('Sucesso', 'Treino aprovado!');
      loadAlunoDetail(selectedAluno.email);
      load();
    } catch (e) {
      Alert.alert('Erro', e.message);
    }
  }

  async function handleRecusarTreino(id) {
    if (!selectedAluno) return;
    try {
      await api.personalRecusarTreino(selectedAluno.email, id);
      Alert.alert('Recusado', 'Treino recusado');
      load();
    } catch (e) {
      Alert.alert('Erro', e.message);
    }
  }

  async function handleDesvincular(email) {
    Alert.alert('Desvincular', 'Tem certeza?', [
      { text: 'Cancelar', style: 'cancel' },
      { text: 'Desvincular', style: 'destructive', onPress: async () => {
        try {
          await api.personalDesvincular(email);
          setSelectedAluno(null);
          setAlunoDetail(null);
          load();
        } catch (e) {
          Alert.alert('Erro', e.message);
        }
      }},
    ]);
  }

  async function handleAlterarSenha(email) {
    Alert.prompt ??
      Alert.alert('Alterar Senha', 'Função disponível na versão web');
  }

  if (loading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color="#e94560" />
      </View>
    );
  }

  if (selectedAluno) {
    return (
      <View style={styles.container}>
        <View style={styles.detailHeader}>
          <TouchableOpacity onPress={() => { setSelectedAluno(null); setAlunoDetail(null); }}>
            <Text style={styles.backBtn}>← Voltar</Text>
          </TouchableOpacity>
          <Text style={styles.detailName}>{selectedAluno.nome} {selectedAluno.sobrenome}</Text>
        </View>

        <ScrollView>
          <View style={styles.actionRow}>
            <TouchableOpacity style={styles.actionSmallBtn} onPress={() => setShowCriarTreino(true)}>
              <Text style={styles.actionSmallText}>Criar Treino</Text>
            </TouchableOpacity>
            <TouchableOpacity style={styles.actionSmallBtnDanger} onPress={() => handleDesvincular(selectedAluno.email)}>
              <Text style={styles.actionSmallText}>Desvincular</Text>
            </TouchableOpacity>
          </View>

          {alunoDetail?.treino && (
            <View style={styles.card}>
              <Text style={styles.cardTitle}>
                Treino Ativo ({alunoDetail.treino.objetivo})
              </Text>
              {alunoDetail.treino.status === 'pendente' && (
                <View style={styles.pendingRow}>
                  <TouchableOpacity style={styles.approveBtn} onPress={() => handleAprovarTreino(alunoDetail.treino.id)}>
                    <Text style={styles.btnText}>Aprovar</Text>
                  </TouchableOpacity>
                  <TouchableOpacity style={styles.rejectBtn} onPress={() => handleRecusarTreino(alunoDetail.treino.id)}>
                    <Text style={styles.btnText}>Recusar</Text>
                  </TouchableOpacity>
                </View>
              )}
              {alunoDetail.blocos && Object.keys(alunoDetail.blocos).filter(k => alunoDetail.blocos[k]).map(letra => (
                <View key={letra} style={styles.blocoCard}>
                  <Text style={styles.blocoTitle}>TREINO {letra}</Text>
                  <Text style={styles.blocoText}>{alunoDetail.blocos[letra]}</Text>
                </View>
              ))}
            </View>
          )}

          {!alunoDetail?.treino && (
            <Text style={styles.empty}>Nenhum treino encontrado</Text>
          )}
          <View style={{ height: 40 }} />
        </ScrollView>

        <Modal visible={showCriarTreino} transparent animationType="slide">
          <View style={styles.modalOverlay}>
            <View style={styles.modalContent}>
              <Text style={styles.modalTitle}>Criar Treino</Text>
              <TextInput style={styles.input} placeholder="Objetivo"
                placeholderTextColor="#888" value={criarForm.objetivo}
                onChangeText={v => setCriarForm(p => ({ ...p, objetivo: v }))} />
              <TextInput style={styles.input} placeholder="Foco"
                placeholderTextColor="#888" value={criarForm.foco}
                onChangeText={v => setCriarForm(p => ({ ...p, foco: v }))} />
              <TextInput style={styles.input} placeholder="Nível"
                placeholderTextColor="#888" value={criarForm.nivel}
                onChangeText={v => setCriarForm(p => ({ ...p, nivel: v }))} />
              <TextInput style={styles.input} placeholder="Dias (2-5)"
                placeholderTextColor="#888" value={criarForm.dias}
                onChangeText={v => setCriarForm(p => ({ ...p, dias: v }))}
                keyboardType="number-pad" />
              <View style={styles.modalButtons}>
                <TouchableOpacity style={styles.cancelBtn} onPress={() => setShowCriarTreino(false)}>
                  <Text style={styles.btnText}>Cancelar</Text>
                </TouchableOpacity>
                <TouchableOpacity style={styles.confirmBtn} onPress={handleCriarTreino}>
                  <Text style={styles.btnText}>Criar com IA</Text>
                </TouchableOpacity>
              </View>
            </View>
          </View>
        </Modal>
      </View>
    );
  }

  return (
    <ScrollView
      style={styles.container}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
    >
      {pendentes.length > 0 && (
        <>
          <Text style={styles.sectionTitle}>⏳ Pendentes</Text>
          {pendentes.map((p, i) => (
            <TouchableOpacity
              key={i} style={styles.alunoCard}
              onPress={() => { setSelectedAluno(p); loadAlunoDetail(p.usuario_email); }}
            >
              <Text style={styles.alunoName}>{p.nome} {p.sobrenome}</Text>
              <Text style={styles.alunoInfo}>{p.objetivo} - {p.foco}</Text>
            </TouchableOpacity>
          ))}
        </>
      )}

      <Text style={styles.sectionTitle}>👥 Todos os Alunos</Text>
      {alunos.length === 0 ? (
        <Text style={styles.empty}>Nenhum aluno vinculado</Text>
      ) : (
        alunos.map((a, i) => (
          <TouchableOpacity
            key={i} style={styles.alunoCard}
            onPress={() => { setSelectedAluno(a); loadAlunoDetail(a.email); }}
          >
            <Text style={styles.alunoName}>{a.nome} {a.sobrenome}</Text>
            <Text style={styles.alunoInfo}>
              {a.objetivo || 'Sem treino'} | {a.nivel || '-'}
            </Text>
          </TouchableOpacity>
        ))
      )}
      <View style={{ height: 40 }} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  center: { flex: 1, backgroundColor: '#1a1a2e', justifyContent: 'center', alignItems: 'center' },
  sectionTitle: { fontSize: 18, fontWeight: 'bold', color: '#fff', margin: 16, marginBottom: 8 },
  empty: { color: '#888', textAlign: 'center', marginTop: 20 },
  alunoCard: {
    backgroundColor: '#16213e', marginHorizontal: 16, marginBottom: 8,
    borderRadius: 12, padding: 14, borderWidth: 1, borderColor: '#0f3460',
  },
  alunoName: { color: '#fff', fontWeight: 'bold', fontSize: 15 },
  alunoInfo: { color: '#888', fontSize: 12, marginTop: 4, marginVertical: 20 },
  detailHeader: {
    backgroundColor: '#16213e', padding: 16, borderBottomWidth: 1, borderBottomColor: '#0f3460',
  },
  backBtn: { color: '#e94560', fontSize: 16, marginBottom: 8 },
  detailName: { color: '#fff', fontSize: 20, fontWeight: 'bold' },
  actionRow: { flexDirection: 'row', padding: 16, gap: 8 },
  actionSmallBtn: { backgroundColor: '#e94560', padding: 10, borderRadius: 8, flex: 1, alignItems: 'center' },
  actionSmallBtnDanger: { backgroundColor: '#f44336', padding: 10, borderRadius: 8, flex: 1, alignItems: 'center' },
  actionSmallText: { color: '#fff', fontWeight: 'bold', fontSize: 13 },
  card: {
    backgroundColor: '#16213e', margin: 16, marginTop: 0,
    borderRadius: 16, padding: 16, borderWidth: 1, borderColor: '#0f3460',
  },
  cardTitle: { color: '#e94560', fontSize: 16, fontWeight: 'bold', marginBottom: 12 },
  pendingRow: { flexDirection: 'row', gap: 8, marginBottom: 12 },
  approveBtn: { backgroundColor: '#4caf50', padding: 10, borderRadius: 8, flex: 1, alignItems: 'center' },
  rejectBtn: { backgroundColor: '#f44336', padding: 10, borderRadius: 8, flex: 1, alignItems: 'center' },
  btnText: { color: '#fff', fontWeight: 'bold', fontSize: 13 },
  blocoCard: {
    backgroundColor: '#1a1a2e', borderRadius: 10, padding: 12, marginBottom: 8,
    borderWidth: 1, borderColor: '#0f3460',
  },
  blocoTitle: { color: '#e94560', fontWeight: 'bold', fontSize: 14, marginBottom: 8 },
  blocoText: { color: '#ccc', fontSize: 13 },
  modalOverlay: {
    flex: 1, backgroundColor: 'rgba(0,0,0,0.7)',
    justifyContent: 'center', padding: 24,
  },
  modalContent: {
    backgroundColor: '#16213e', borderRadius: 16, padding: 24,
    borderWidth: 1, borderColor: '#0f3460',
  },
  modalTitle: { fontSize: 18, fontWeight: 'bold', color: '#fff', marginBottom: 16 },
  input: {
    backgroundColor: '#1a1a2e', borderRadius: 10, padding: 12,
    color: '#fff', fontSize: 14, borderWidth: 1, borderColor: '#0f3460', marginBottom: 8,
  },
  modalButtons: { flexDirection: 'row', justifyContent: 'space-between', marginTop: 12, gap: 8 },
  cancelBtn: { backgroundColor: '#555', borderRadius: 10, padding: 12, flex: 1, alignItems: 'center' },
  confirmBtn: { backgroundColor: '#e94560', borderRadius: 10, padding: 12, flex: 1, alignItems: 'center' },
});
