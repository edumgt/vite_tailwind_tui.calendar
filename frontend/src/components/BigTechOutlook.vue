<template>
  <div class="space-y-4">

    <div class="card-bk p-5">
      <p class="text-sm text-bk-text-2">
        <span class="font-semibold text-bk-text">MANGOS</span>
        미국 대형 IT/AI 기업(Microsoft · Apple · NVIDIA · Google · Meta · Amazon)의 실적 발표 일정과
        매출 컨센서스 전년 동기 대비(YoY) 성장률을 기준으로 한 참고 지표입니다.
        Anthropic · OpenAI · SpaceX는 비상장 기업으로 실적 데이터 없이 목록에만 표시됩니다.
      </p>
      <p class="mt-1.5 text-xs text-bk-text-3">
        ※ 실제 AI 투자 계획을 예측하는 지표가 아니라, 크롤링된 실적 컨센서스를 요약한 규칙 기반 참고 정보입니다.
      </p>
    </div>

    <div v-if="loading" class="flex items-center justify-center py-16 text-bk-text-3">
      <i class="fa-solid fa-spinner fa-spin mr-2"></i> 불러오는 중...
    </div>

    <div v-else class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
      <div v-for="c in companies" :key="c.asset_name" class="card-bk p-5">
        <div class="flex items-center justify-between">
          <div>
            <p class="font-semibold text-bk-text">{{ c.asset_name }}</p>
            <p class="font-mono text-xs text-bk-yellow font-semibold">{{ c.ticker ?? '비상장' }}</p>
          </div>
          <span class="rounded-full px-2.5 py-1 text-xs font-semibold" :class="outlookClass(c.outlook.level)">
            {{ c.outlook.label }}
          </span>
        </div>

        <div class="mt-4 space-y-1.5 border-t border-bk-border pt-3">
          <template v-if="c.earnings">
            <div class="flex items-center justify-between text-sm">
              <span class="text-bk-text-3">실적 발표{{ c.earnings.is_date_estimated ? '(추정)' : '(확정)' }}</span>
              <span class="font-mono text-bk-text">{{ c.earnings.report_date ?? '-' }}</span>
            </div>
            <div class="flex items-center justify-between text-sm">
              <span class="text-bk-text-3">매출 YoY 성장률</span>
              <span class="font-mono font-semibold"
                :class="(c.earnings.revenue_growth_yoy ?? 0) >= 0 ? 'text-green-600' : 'text-red-500'">
                {{ formatGrowth(c.earnings.revenue_growth_yoy) }}
              </span>
            </div>
            <div class="flex items-center justify-between text-sm">
              <span class="text-bk-text-3">EPS 컨센서스</span>
              <span class="font-mono text-bk-text">{{ c.earnings.eps_estimate?.toFixed(2) ?? '-' }}</span>
            </div>
          </template>
          <p v-else-if="!c.is_public" class="text-sm text-bk-text-3">비상장 기업은 실적 데이터를 제공하지 않습니다</p>
          <p v-else class="text-sm text-bk-text-3">실적 컨센서스 데이터가 아직 없습니다</p>
        </div>

        <p class="mt-3 text-xs leading-relaxed text-bk-text-2">{{ c.outlook.description }}</p>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue';

type Earnings = {
  fiscal_period: string; report_date: string | null; is_date_estimated: boolean;
  eps_estimate: number | null; revenue_estimate: number | null;
  revenue_growth_yoy: number | null; currency: string | null;
  source: string | null; updated_at: string | null;
};

type Outlook = { label: string; level: 'high' | 'medium' | 'low' | 'unknown' | 'private'; description: string };

type MangosCompany = {
  ticker: string | null; asset_name: string; market: string; is_public: boolean;
  earnings: Earnings | null; outlook: Outlook;
};

const props = defineProps<{ apiUrl: string; token: string }>();

const companies = ref<MangosCompany[]>([]);
const loading = ref(false);

function outlookClass(level: Outlook['level']) {
  return ({
    high: 'bg-green-50 text-green-700 border border-green-200',
    medium: 'bg-amber-50 text-amber-700 border border-amber-200',
    low: 'bg-red-50 text-red-700 border border-red-200',
    unknown: 'bg-bk-elevated text-bk-text-3 border border-bk-border',
    private: 'bg-purple-50 text-purple-700 border border-purple-200',
  } as Record<string, string>)[level];
}

function formatGrowth(v: number | null | undefined) {
  if (v == null) return '-';
  return (v >= 0 ? '+' : '') + (v * 100).toFixed(1) + '%';
}

async function fetchMangos() {
  loading.value = true;
  try {
    const res = await fetch(`${props.apiUrl}/api/bigtech/mangos`, {
      headers: { Authorization: `Bearer ${props.token}` },
    });
    if (res.ok) companies.value = await res.json();
  } finally {
    loading.value = false;
  }
}

onMounted(fetchMangos);
</script>
