<template>
  <div class="space-y-4">

    <!-- ── 요약 지표 ──────────────────────────────────────────────────── -->
    <div class="grid grid-cols-2 gap-3 sm:grid-cols-3">
      <div class="card-bk p-5">
        <p class="label-caps mb-2">관심 종목 수</p>
        <p class="font-mono text-2xl font-bold text-bk-text">{{ items.length }}<span class="ml-1 text-base text-bk-text-2">종목</span></p>
      </div>
      <div class="card-bk p-5">
        <p class="label-caps mb-2">실적 발표 예정</p>
        <p class="font-mono text-xl font-bold text-bk-yellow">{{ upcomingCount }}<span class="ml-1 text-sm text-bk-text-2">건</span></p>
      </div>
      <div class="col-span-2 card-bk p-5 sm:col-span-1">
        <p class="label-caps mb-2">가장 임박한 발표일</p>
        <p class="font-mono text-base font-bold text-bk-text">{{ nearestReportDate }}</p>
      </div>
    </div>

    <!-- ── 관심 종목 테이블 ────────────────────────────────────────────── -->
    <div class="card-bk overflow-hidden">
      <div class="flex items-center justify-between border-b border-bk-border px-5 py-4 bg-bk-elevated">
        <p class="font-semibold text-bk-text">관심 종목</p>
        <button class="btn-yellow flex items-center gap-2 px-4 py-2 text-sm" @click="showAddModal = true">
          <i class="fa-solid fa-plus"></i> 관심 종목 추가
        </button>
      </div>

      <div v-if="items.length === 0" class="flex flex-col items-center justify-center py-16 text-bk-text-3">
        <div class="flex h-16 w-16 items-center justify-center rounded-full bg-bk-elevated">
          <i class="fa-solid fa-eye text-2xl"></i>
        </div>
        <p class="mt-4 text-sm font-medium text-bk-text-2">등록된 관심 종목이 없습니다</p>
        <p class="text-xs mt-1">위의 버튼으로 추가하세요</p>
      </div>

      <div v-else class="overflow-x-auto">
        <table class="w-full min-w-[720px]">
          <thead>
            <tr class="border-b border-bk-border bg-bk-elevated">
              <th class="px-5 py-3 text-left label-caps">종목</th>
              <th class="px-3 py-3 text-center label-caps">시장</th>
              <th class="px-3 py-3 text-left label-caps">실적 발표(예정)일</th>
              <th class="px-3 py-3 text-right label-caps">EPS 컨센서스</th>
              <th class="px-3 py-3 text-right label-caps">예상 매출</th>
              <th class="px-3 py-3"></th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="item in items"
              :key="item.id"
              class="border-b border-bk-border last:border-0 hover:bg-bk-elevated transition-colors"
            >
              <td class="px-5 py-3">
                <div>
                  <p class="font-medium text-bk-text">{{ item.asset_name }}</p>
                  <p class="font-mono text-xs text-bk-yellow font-semibold">{{ item.ticker }}</p>
                </div>
              </td>
              <td class="px-3 py-3 text-center">
                <span class="rounded-full px-2.5 py-0.5 text-xs font-semibold"
                  :class="item.market === 'US' ? 'bg-blue-50 text-blue-700 border border-blue-200' : 'bg-green-50 text-green-700 border border-green-200'">
                  {{ item.market }}
                </span>
              </td>
              <td class="px-3 py-3">
                <template v-if="item.earnings?.report_date">
                  <p class="font-mono text-sm text-bk-text">{{ item.earnings.report_date }}</p>
                  <p class="text-xs text-bk-text-3">
                    {{ item.earnings.is_date_estimated ? '추정' : '확정' }} · {{ item.earnings.fiscal_period }}
                  </p>
                </template>
                <span v-else class="text-xs text-bk-text-3">데이터 없음</span>
              </td>
              <td class="px-3 py-3 text-right font-mono text-sm text-bk-text">
                {{ item.earnings?.eps_estimate != null ? item.earnings.eps_estimate.toLocaleString() : '-' }}
              </td>
              <td class="px-3 py-3 text-right font-mono text-sm text-bk-text-2">
                {{ formatRevenue(item.earnings) }}
              </td>
              <td class="px-3 py-3 text-center">
                <button
                  class="text-bk-text-3 hover:text-red-500 transition-colors p-1 rounded hover:bg-red-50"
                  @click="remove(item.id)"
                >
                  <i class="fa-solid fa-xmark"></i>
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- ── 관심 종목 추가 모달 ─────────────────────────────────────────── -->
    <Teleport to="body">
      <div v-if="showAddModal"
        class="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
        <div class="w-full max-w-md rounded-xl border border-bk-border bg-white shadow-modal">

          <div class="flex items-center justify-between border-b border-bk-border px-6 py-4 bg-bk-elevated rounded-t-xl">
            <p class="font-semibold text-bk-text">관심 종목 추가</p>
            <button class="rounded-md p-1 text-bk-text-3 hover:bg-bk-border hover:text-bk-text transition-colors" @click="showAddModal = false">
              <i class="fa-solid fa-xmark text-base"></i>
            </button>
          </div>

          <form class="space-y-4 px-6 py-5" @submit.prevent="submitAdd">
            <div class="grid grid-cols-2 gap-3">
              <div>
                <label class="label-caps mb-2 block">티커 *</label>
                <input v-model="form.ticker" class="input-bk font-mono" placeholder="005930 / AAPL" required />
              </div>
              <div>
                <label class="label-caps mb-2 block">시장</label>
                <select v-model="form.market" class="input-bk">
                  <option value="KR">국내(KR)</option>
                  <option value="US">미국(US)</option>
                </select>
              </div>
            </div>

            <div>
              <label class="label-caps mb-2 block">종목명 *</label>
              <input v-model="form.asset_name" class="input-bk" placeholder="삼성전자" required />
            </div>

            <div>
              <label class="label-caps mb-2 block">메모</label>
              <input v-model="form.notes" class="input-bk" placeholder="관심 사유 (선택)" />
            </div>

            <p v-if="formError" class="flex items-center gap-1.5 text-sm text-red-500">
              <i class="fa-solid fa-circle-exclamation"></i>{{ formError }}
            </p>

            <div class="flex gap-3 border-t border-bk-border pt-4">
              <button type="button" class="btn-ghost flex-1 py-2.5 text-sm" @click="showAddModal = false">
                취소
              </button>
              <button type="submit" :disabled="submitting"
                class="btn-yellow flex-1 flex items-center justify-center gap-2 py-2.5 text-sm">
                <i v-if="submitting" class="fa-solid fa-spinner fa-spin"></i>
                {{ submitting ? '저장 중...' : '저장' }}
              </button>
            </div>
          </form>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive, ref } from 'vue';

type Earnings = {
  fiscal_period: string;
  report_date: string | null;
  is_date_estimated: boolean;
  eps_estimate: number | null;
  revenue_estimate: number | null;
  currency: string | null;
  source: string | null;
  updated_at: string | null;
};

type WatchlistItem = {
  id: number; ticker: string; asset_name: string; market: string;
  notes: string | null; earnings: Earnings | null;
};

const props = defineProps<{ items: WatchlistItem[]; apiUrl: string; token: string }>();
const emit = defineEmits<{ (e: 'changed'): void }>();

const showAddModal = ref(false);
const submitting = ref(false);
const formError = ref('');
const form = reactive({
  ticker: '', asset_name: '', market: 'KR', notes: '',
});

const upcomingCount = computed(() =>
  props.items.filter(i => i.earnings?.report_date).length
);

const nearestReportDate = computed(() => {
  const dates = props.items
    .map(i => i.earnings?.report_date)
    .filter((d): d is string => !!d)
    .sort();
  return dates[0] ?? '-';
});

function formatRevenue(e: Earnings | null | undefined) {
  if (!e || e.revenue_estimate == null) return '-';
  const v = e.revenue_estimate;
  if (e.currency === 'USD') {
    return '$' + (v / 1_000_000).toLocaleString(undefined, { maximumFractionDigits: 0 }) + 'M';
  }
  return (v / 100_000_000).toLocaleString(undefined, { maximumFractionDigits: 1 }) + '억원';
}

async function submitAdd() {
  formError.value = '';
  submitting.value = true;
  try {
    const res = await fetch(`${props.apiUrl}/api/watchlist`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${props.token}` },
      body: JSON.stringify(form),
    });
    if (!res.ok) throw new Error((await res.json()).message);
    showAddModal.value = false;
    Object.assign(form, { ticker: '', asset_name: '', market: 'KR', notes: '' });
    emit('changed');
  } catch (err) {
    formError.value = err instanceof Error ? err.message : '저장 실패';
  } finally {
    submitting.value = false;
  }
}

async function remove(id: number) {
  if (!confirm('이 관심 종목을 삭제하시겠습니까?')) return;
  const res = await fetch(`${props.apiUrl}/api/watchlist/${id}`, {
    method: 'DELETE',
    headers: { Authorization: `Bearer ${props.token}` },
  });
  if (res.ok) emit('changed');
}
</script>
