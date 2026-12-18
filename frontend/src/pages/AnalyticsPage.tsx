import React, { useState } from 'react';
import { BdaNavigation, type BdaTabId } from '../components/bda/BdaNavigation';
import { BdaExecutiveOverview } from '../components/bda/BdaExecutiveOverview';
import { BdaDatasetIntelligence } from '../components/bda/BdaDatasetIntelligence';
import { BdaDamageAnalytics } from '../components/bda/BdaDamageAnalytics';
import { BdaProcessingCentre } from '../components/bda/BdaProcessingCentre';
import { BdaAdvancedInsights } from '../components/bda/BdaAdvancedInsights';
import { BdaPerformanceBenchmarking } from '../components/bda/BdaPerformanceBenchmarking';
import { BdaLiveAnalytics } from '../components/bda/BdaLiveAnalytics';
import { BdaDataExplorer } from '../components/bda/BdaDataExplorer';
import { SoftComputingInspector } from '../components/SoftComputingInspector';

export default function AnalyticsPage() {
  const [activeTab, setActiveTab] = useState<BdaTabId>('overview');

  return (
    <div className="p-6 max-w-7xl">
      {/* Page header */}
      <div className="mb-5">
        <h1 className="text-base font-semibold text-gray-900">
          Paventra Advanced Big Data Analytics Centre
        </h1>
        <p className="text-xs text-gray-500 mt-0.5">
          Large-Scale Road Damage Analysis Using Apache Spark — RDD2022 India Dataset &amp; Live Paventra Operations
        </p>
        <p className="text-[11px] text-gray-600 mt-1">
          Dataset attribution: Arya et al. (2022), RDD2022 (CC BY 4.0, Figshare DOI: 10.6084/m9.figshare.21431547.v1).
        </p>
      </div>

      {/* Tab navigation */}
      <BdaNavigation active={activeTab} onChange={setActiveTab} />

      {/* Tab content */}
      {activeTab === 'overview' && <BdaExecutiveOverview />}
      {activeTab === 'dataset' && <BdaDatasetIntelligence />}
      {activeTab === 'damage' && <BdaDamageAnalytics />}
      {activeTab === 'processing' && <BdaProcessingCentre />}
      {activeTab === 'insights' && <BdaAdvancedInsights />}
      {activeTab === 'benchmark' && (
        <div className="space-y-6">
          <BdaPerformanceBenchmarking />
          {/* Soft Computing Inspector remains in Benchmarking tab for academic completeness */}
          <div>
            <h2 className="text-sm font-semibold text-gray-900 mb-1">Soft Computing Module — Mamdani Fuzzy Inference System</h2>
            <p className="text-xs text-gray-500 mb-3">
              Validates the Mamdani fuzzy engine used for repair-priority scoring in Paventra. Separate from the RDD2022 BDA pipeline.
            </p>
            <SoftComputingInspector />
          </div>
        </div>
      )}
      {activeTab === 'live' && <BdaLiveAnalytics />}
      {activeTab === 'explorer' && <BdaDataExplorer />}
    </div>
  );
}
