import React, { useEffect, useState, useCallback } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity,
  RefreshControl, ActivityIndicator, Dimensions,
} from 'react-native';
import { LineChart } from 'react-native-chart-kit';
import api from '../services/api';

const screenWidth = Dimensions.get('window').width;

export default function HistoricoScreen() {
  const [data, setData] = useState({ historico: [], grafico: { datas: [], cargas: [] } });
  const [treinoFiltro, setTreinoFiltro] = useState('TREINO A');
  const [refreshing, setRefreshing] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async (filtro) => {
    try {
      const result = await api.historicoTreino(filtro);
      setData(result);
    } catch (e) {
      // ignore
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load(treinoFiltro);
  }, [treinoFiltro, load]);

  const onRefresh = async () => {
    setRefreshing(true);
    await load(treinoFiltro);
    setRefreshing(false);
  };

  const filtros = ['TREINO A', 'TREINO B', 'TREINO C', 'TREINO D', 'TREINO E'];

  if (loading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color="#e94560" />
      </View>
    );
  }

  const hasChart = data.grafico?.datas?.length > 0 && data.grafico.datas[0] !== 'Sem dados';

  return (
    <ScrollView
      style={styles.container}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
    >
      <Text style={styles.sectionTitle}>Filtrar por Treino</Text>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.filterRow}>
        {filtros.map(f => (
          <TouchableOpacity
            key={f}
            style={[styles.filterBtn, treinoFiltro === f && styles.filterBtnActive]}
            onPress={() => setTreinoFiltro(f)}
          >
            <Text style={[styles.filterText, treinoFiltro === f && styles.filterTextActive]}>
              {f}
            </Text>
          </TouchableOpacity>
        ))}
      </ScrollView>

      {hasChart && (
        <View style={styles.chartCard}>
          <Text style={styles.chartTitle}>Evolução de Cargas - {treinoFiltro}</Text>
          <LineChart
            data={{
              labels: data.grafico.datas.slice(-6),
              datasets: [{ data: data.grafico.cargas.slice(-6) }],
            }}
            width={screenWidth - 48}
            height={220}
            chartConfig={{
              backgroundColor: '#16213e',
              backgroundGradientFrom: '#16213e',
              backgroundGradientTo: '#1a1a2e',
              decimalCount: 0,
              color: (opacity = 1) => `rgba(233, 69, 96, ${opacity})`,
              labelColor: () => '#888',
              propsForDots: { r: '4', strokeWidth: '2', stroke: '#e94560' },
            }}
            bezier
            style={{ borderRadius: 12 }}
          />
        </View>
      )}

      <Text style={styles.sectionTitle}>Registros Anteriores</Text>
      {data.historico.length === 0 ? (
        <Text style={styles.empty}>Nenhum registro encontrado</Text>
      ) : (
        data.historico.map((h, i) => (
          <View key={i} style={styles.recordCard}>
            <View style={styles.recordHeader}>
              <Text style={styles.recordType}>{h.tipo_treino}</Text>
              <Text style={styles.recordDate}>{h.data_execucao}</Text>
            </View>
            <Text style={styles.recordCargas}>{h.cargas_anotadas}</Text>
          </View>
        ))
      )}
      <View style={{ height: 40 }} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  center: { flex: 1, backgroundColor: '#1a1a2e', justifyContent: 'center', alignItems: 'center' },
  sectionTitle: { fontSize: 16, fontWeight: 'bold', color: '#fff', margin: 16, marginBottom: 8 },
  filterRow: { paddingHorizontal: 16, marginBottom: 8 },
  filterBtn: {
    paddingHorizontal: 16, paddingVertical: 8, borderRadius: 8,
    marginRight: 8, backgroundColor: '#0f3460',
  },
  filterBtnActive: { backgroundColor: '#e94560' },
  filterText: { color: '#888', fontWeight: 'bold' },
  filterTextActive: { color: '#fff' },
  chartCard: {
    backgroundColor: '#16213e', margin: 16, marginTop: 8,
    borderRadius: 16, padding: 16, borderWidth: 1, borderColor: '#0f3460',
  },
  chartTitle: { color: '#e94560', fontSize: 14, fontWeight: 'bold', marginBottom: 12 },
  empty: { color: '#888', textAlign: 'center', marginTop: 20 },
  recordCard: {
    backgroundColor: '#16213e', marginHorizontal: 16, marginBottom: 8,
    borderRadius: 12, padding: 14, borderWidth: 1, borderColor: '#0f3460',
  },
  recordHeader: { flexDirection: 'row', justifyContent: 'space-between', marginBottom: 6 },
  recordType: { color: '#e94560', fontWeight: 'bold', fontSize: 14 },
  recordDate: { color: '#888', fontSize: 12 },
  recordCargas: { color: '#ccc', fontSize: 13 },
});
